#!/usr/bin/env bash
# Bake the Stockfish worker AMI from 組員 2's worker/ folder (plan 3.7).
#
#   ./build_worker_ami.sh <repo-root>            # repo-root contains worker/install_worker.sh
#   ./build_worker_ami.sh <repo-root> --deploy   # also roll the new AMI out to the ASG
#   ./build_worker_ami.sh <repo-root> --type t3.large   # build machine size (default t3.medium)
#
# How it works (no git credentials needed, works for a private repo):
#   1. tar the worker/ folder and upload it to s3://<bucket>/artifacts/ami-build/
#   2. start a temporary Amazon Linux 2023 instance in PUBLIC subnet A (it has internet there,
#      unlike the real workers), download the tarball, run worker/install_worker.sh
#   3. the instance uploads its install log to S3 and shuts itself down
#   4. if install_worker.sh exited 0: create the AMI, terminate the temporary instance
#
# Contract for install_worker.sh (組員 2):
#   - run as root on Amazon Linux 2023 x86_64, from the repo root (cwd), with internet access
#   - install Python packages, Stockfish and the worker code so that NOTHING is downloaded at boot
#   - install and enable  /etc/systemd/system/stockfish-worker.service  with
#       EnvironmentFile=/etc/worker.env   (QUEUE_URL, TABLE_NAME, BUCKET, AWS_REGION)
#     The Launch Template writes /etc/worker.env at boot and then restarts the service.
#   - exit non-zero on any failure (use set -euo pipefail)
source "$(dirname "$0")/common.sh"

[ $# -ge 1 ] || die "usage: $0 <repo-root> [--deploy] [--type <instance-type>]"
SRC="$(cd "$1" && pwd)"; shift
DEPLOY=false
# The build machine only runs install_worker.sh once, so a bigger type is cheap and faster.
# The AMI itself works on any x86_64 type, including the t3.small workers.
BUILD_TYPE="t3.medium"
while [ $# -gt 0 ]; do
  case "$1" in
    --deploy) DEPLOY=true ;;
    --type) BUILD_TYPE="$2"; shift ;;
    *) die "unknown argument: $1" ;;
  esac
  shift
done
[ -f "$SRC/worker/install_worker.sh" ] || die "$SRC/worker/install_worker.sh not found"
stack_exists "$APP_STACK" || die "deploy the app stack first (the build instance uses its public subnet)"

TS="$(date -u +%Y%m%d-%H%M%S)"
BUCKET="$(stack_output "$DATA_STACK" BucketName)"
KEY="artifacts/ami-build/worker-src-$TS.tgz"
LOGKEY="artifacts/ami-build/build-$TS.log"

log "packing $SRC/worker -> s3://$BUCKET/$KEY"
tar -C "$SRC" -czf "/tmp/worker-src-$TS.tgz" worker
aws s3 cp "/tmp/worker-src-$TS.tgz" "s3://$BUCKET/$KEY" --only-show-errors

AMI_BASE="$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
  --query Parameter.Value --output text)"

USERDATA="$(cat <<EOF
#!/bin/bash
exec > /var/log/ami-build.log 2>&1
set -x
export AWS_REGION=$AWS_REGION AWS_DEFAULT_REGION=$AWS_REGION
rc=1
if aws s3 cp s3://$BUCKET/$KEY /tmp/src.tgz; then
  rm -rf /opt/stockfish-src && mkdir -p /opt/stockfish-src
  tar -xzf /tmp/src.tgz -C /opt/stockfish-src
  cd /opt/stockfish-src && bash worker/install_worker.sh
  rc=\$?
fi
systemctl stop stockfish-worker 2>/dev/null || true
rm -f /etc/worker.env
echo "INSTALL_EXIT=\$rc"
aws s3 cp /var/log/ami-build.log s3://$BUCKET/$LOGKEY
shutdown -h now
EOF
)"

log "launching build instance ($BUILD_TYPE) in $(stack_output "$APP_STACK" PublicSubnetA)"
IID="$(aws ec2 run-instances \
  --image-id "$AMI_BASE" --instance-type "$BUILD_TYPE" \
  --subnet-id "$(stack_output "$APP_STACK" PublicSubnetA)" \
  --security-group-ids "$(stack_output "$APP_STACK" WebSecurityGroup)" \
  --iam-instance-profile Name=LabInstanceProfile \
  --instance-initiated-shutdown-behavior stop \
  --metadata-options HttpTokens=required \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=16,VolumeType=gp3}' \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=stockfish-ami-build},{Key=Project,Value=stockfish}]" \
  --user-data "$USERDATA" \
  --query 'Instances[0].InstanceId' --output text)"
log "build instance $IID; waiting for install_worker.sh to finish (up to 30 min)"

cleanup_build() { aws ec2 terminate-instances --instance-ids "$IID" >/dev/null || true; }
state=""
for i in $(seq 1 180); do
  state="$(aws ec2 describe-instances --instance-ids "$IID" \
    --query 'Reservations[0].Instances[0].State.Name' --output text)"
  [ "$state" = "stopped" ] && break
  sleep 10
done
[ "$state" = "stopped" ] || { cleanup_build; die "build instance did not finish in 30 minutes"; }

aws s3 cp "s3://$BUCKET/$LOGKEY" "$LOG_DIR/ami-build-$TS.log" --only-show-errors \
  || { cleanup_build; die "no build log uploaded; check the instance console output"; }
if ! grep -q '^INSTALL_EXIT=0$' "$LOG_DIR/ami-build-$TS.log"; then
  tail -40 "$LOG_DIR/ami-build-$TS.log"
  cleanup_build
  die "install_worker.sh failed; full log: infra/logs/ami-build-$TS.log (send it to 組員 2)"
fi

log "install OK; creating AMI"
AMI="$(aws ec2 create-image --instance-id "$IID" --name "stockfish-worker-$TS" \
  --description "Stockfish worker baked $TS" \
  --tag-specifications "ResourceType=image,Tags=[{Key=Project,Value=stockfish}]" \
                       "ResourceType=snapshot,Tags=[{Key=Project,Value=stockfish}]" \
  --query ImageId --output text)"
for i in $(seq 1 90); do
  s="$(aws ec2 describe-images --image-ids "$AMI" --query 'Images[0].State' --output text)"
  [ "$s" = "available" ] && break
  [ "$s" = "failed" ] && { cleanup_build; die "AMI creation failed"; }
  sleep 10
done
cleanup_build
echo "$TS $AMI $(basename "$SRC")" >> "$LOG_DIR/amis.txt"
log "AMI ready: $AMI (recorded in infra/logs/amis.txt)"

if $DEPLOY; then
  "$SCRIPT_DIR/deploy.sh" --worker-ami "$AMI"
else
  echo "Roll it out with:  ./infra/scripts/deploy.sh --worker-ami $AMI"
fi
