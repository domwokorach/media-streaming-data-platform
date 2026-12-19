#!/usr/bin/env bash
# Resolve the running media-platform-api task's public IP and require GET /healthz -> 200.
set -euo pipefail
CLUSTER=${CLUSTER:-media-platform-cluster}
SERVICE=${SERVICE:-media-platform-api}
task=$(aws ecs list-tasks --cluster "$CLUSTER" --service-name "$SERVICE" --desired-status RUNNING --query 'taskArns[0]' --output text)
eni=$(aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$task" --query 'tasks[0].attachments[0].details[?name==`networkInterfaceId`].value|[0]' --output text)
ip=$(aws ec2 describe-network-interfaces --network-interface-ids "$eni" --query 'NetworkInterfaces[0].Association.PublicIp' --output text)
echo "task public IP: $ip"
for i in $(seq 1 12); do
  code=$(curl -s -o /dev/null -m 5 -w '%{http_code}' "http://$ip:8080/healthz" || true)
  echo "attempt $i: HTTP $code"
  [ "$code" = 200 ] && { curl -s "http://$ip:8080/healthz"; echo; exit 0; }
  sleep 10
done
exit 1
