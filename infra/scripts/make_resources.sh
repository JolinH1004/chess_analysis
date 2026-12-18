#!/usr/bin/env bash
# Writes infra/resources.md (spec 3.1: the list every member takes names/URLs/ARNs from).
# Each member gets the same names; only the account ID, bucket suffix and ALB URL differ.
source "$(dirname "$0")/common.sh"

OUT="$INFRA_DIR/resources.md"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"

row() { printf '| %s | `%s` |\n' "$1" "$2"; }
{
  echo "# 資源清單（自動產生，請勿手動修改）"
  echo
  echo "- 產生時間：$(now_iso)"
  echo "- 帳號：$ACCOUNT　區域：$AWS_REGION"
  echo "- 重新產生：\`./infra/scripts/make_resources.sh\`"
  echo
  echo "## 資料層（stack: $DATA_STACK，跨 session 保留）"
  echo
  echo "| 項目 | 值 |"
  echo "|---|---|"
  for k in QueueUrl QueueArn DlqUrl DlqArn TableName TableArn BucketName BucketArn; do
    row "$k" "$(stack_output "$DATA_STACK" "$k")"
  done
  echo
  if stack_exists "$APP_STACK"; then
    echo "## 應用層（stack: $APP_STACK，每次 session 結束刪除）"
    echo
    echo "| 項目 | 值 |"
    echo "|---|---|"
    for k in AlbUrl WorkerConfig WorkerMode WorkerInstanceType AsgName LaunchTemplateId VpcId \
             AzA AzB PublicSubnetA PublicSubnetB PrivateSubnetA PrivateSubnetB \
             WebInstanceA WebInstanceB TargetGroupArn SqsEndpointId LogsEndpointId; do
      row "$k" "$(stack_output "$APP_STACK" "$k")"
    done
    echo
    echo "## 目前的 Worker"
    echo
    echo "| Instance | AZ | 狀態 | 健康 |"
    echo "|---|---|---|---|"
    list_workers | awk '{printf "| `%s` | %s | %s | %s |\n", $1, $2, $3, $4}'
  else
    echo "## 應用層：目前沒有部署（執行 \`./infra/scripts/deploy.sh\`）"
  fi
  echo
  echo "## 設定檔（EC2 開機時由 CloudFormation 寫入）"
  echo
  echo "Worker：\`/etc/worker.env\`　Web：\`/etc/web.env\`"
  echo
  echo '```'
  echo "QUEUE_URL=$(stack_output "$DATA_STACK" QueueUrl)"
  echo "TABLE_NAME=$(stack_output "$DATA_STACK" TableName)"
  echo "BUCKET=$(stack_output "$DATA_STACK" BucketName)"
  echo "AWS_REGION=$AWS_REGION"
  echo '```'
} > "$OUT"
log "wrote $OUT"
cat "$OUT"
