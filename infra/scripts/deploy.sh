#!/usr/bin/env bash
# Deploy (or update) the whole environment in the current Learner Lab account.
#
#   ./deploy.sh                      # same settings as last time (first time: config C, placeholders)
#   ./deploy.sh B                    # deploy / switch to config B
#   ./deploy.sh --worker-ami ami-0123456789abcdef0     # use the baked Stockfish worker AMI
#   ./deploy.sh --placeholder-worker                    # back to the placeholder worker
#   ./deploy.sh --repo https://github.com/<org>/<repo>.git [--branch main]   # web from the team repo
#   ./deploy.sh --recreate-web       # repo has new commits: rebuild so the Web EC2 install again
#   ./deploy.sh --worker-type t3.medium
#
# Settings are remembered in infra/deploy.env, so they survive teardown.sh (which deletes the
# app stack every day). Takes about 5-8 minutes when the app stack has to be created.
source "$(dirname "$0")/common.sh"

PARAM_FILE="$INFRA_DIR/deploy.env"
KEYS=(WorkerConfig WorkerAmiId WorkerInstanceType WebRepoUrl WebRepoBranch EnableSsmEndpoints)
declare -A P=([WorkerConfig]=C [WorkerAmiId]="" [WorkerInstanceType]=t3.small
              [WebRepoUrl]="" [WebRepoBranch]=main [EnableSsmEndpoints]=false)

# saved settings from earlier runs
if [ -f "$PARAM_FILE" ]; then
  while IFS='=' read -r k v; do
    if [[ " ${KEYS[*]} " == *" $k "* ]]; then P[$k]="$v"; fi
  done < "$PARAM_FILE"
fi

RECREATE_WEB=false
while [ $# -gt 0 ]; do
  case "$1" in
    A|B|C) P[WorkerConfig]="$1" ;;
    --worker-ami) P[WorkerAmiId]="$2"; shift ;;
    --placeholder-worker) P[WorkerAmiId]="" ;;
    --repo) P[WebRepoUrl]="$2"; shift ;;
    --branch) P[WebRepoBranch]="$2"; shift ;;
    --worker-type) P[WorkerInstanceType]="$2"; shift ;;
    --ssm-endpoints) P[EnableSsmEndpoints]="$2"; shift ;;
    --recreate-web) RECREATE_WEB=true ;;
    *) die "unknown argument: $1" ;;
  esac
  shift
done

: > "$PARAM_FILE"
for k in "${KEYS[@]}"; do echo "$k=${P[$k]}" >> "$PARAM_FILE"; done

log "account $(aws sts get-caller-identity --query Account --output text), region $AWS_REGION"
log "settings: $(tr '\n' ' ' < "$PARAM_FILE")"

log "1/4 data stack ($DATA_STACK)"
aws cloudformation deploy \
  --stack-name "$DATA_STACK" \
  --template-file "$TEMPLATE_DIR/data.yaml" \
  --parameter-overrides "GroupName=$GROUP_NAME" \
  --no-fail-on-empty-changeset

BUCKET="$(stack_output "$DATA_STACK" BucketName)"

log "2/4 upload placeholder web/worker to s3://$BUCKET/artifacts/placeholder/"
aws s3 cp "$INFRA_DIR/placeholder/worker.py" "s3://$BUCKET/artifacts/placeholder/worker.py" --only-show-errors
aws s3 cp "$INFRA_DIR/placeholder/web.py" "s3://$BUCKET/artifacts/placeholder/web.py" --only-show-errors

# The Web EC2 install their code only on first boot. If the web source changed, a stack update
# would just restart them with the old code, so the app stack is rebuilt instead.
if stack_exists "$APP_STACK"; then
  if $RECREATE_WEB \
     || [ "$(stack_param "$APP_STACK" WebRepoUrl)" != "${P[WebRepoUrl]}" ] \
     || [ "$(stack_param "$APP_STACK" WebRepoBranch)" != "${P[WebRepoBranch]}" ]; then
    log "web source changed: deleting $APP_STACK so the Web EC2 install the new code (about 5 minutes)"
    aws autoscaling resume-processes --auto-scaling-group-name "$(asg_name)" 2>/dev/null || true
    aws cloudformation delete-stack --stack-name "$APP_STACK"
    aws cloudformation wait stack-delete-complete --stack-name "$APP_STACK"
  fi
fi

log "3/4 app stack ($APP_STACK)"
OVERRIDES=()
for k in "${KEYS[@]}"; do OVERRIDES+=("$k=${P[$k]}"); done
aws cloudformation deploy --stack-name "$APP_STACK" --template-file "$TEMPLATE_DIR/app.yaml" \
  --no-fail-on-empty-changeset --parameter-overrides "${OVERRIDES[@]}"

log "4/4 waiting for workers and web targets"
wait_asg_ready
aws elbv2 wait target-in-service --target-group-arn "$(stack_output "$APP_STACK" TargetGroupArn)" \
  || log "WARNING: web targets not healthy yet; check /var/log/stockfish-bootstrap.log on the Web EC2"

"$SCRIPT_DIR/make_resources.sh" >/dev/null

echo
echo "Config:       $(stack_output "$APP_STACK" WorkerConfig)"
echo "Worker:       $(stack_output "$APP_STACK" WorkerMode) on $(stack_output "$APP_STACK" WorkerInstanceType)"
echo "Web source:   ${P[WebRepoUrl]:-placeholder web}"
echo "ALB URL:      $(stack_output "$APP_STACK" AlbUrl)"
echo "Workers (instance / AZ / state / health):"
list_workers | sed 's/^/  /'
echo
echo "Resource list written to infra/resources.md. Smoke test: ./infra/scripts/smoke_test.sh"
