#!/bin/bash
set -euo pipefail

pub=$(cat /tmp/muzshare_actions.pub)
touch ~/.ssh/authorized_keys
chmod 700 ~/.ssh
chmod 600 ~/.ssh/authorized_keys
grep -qxF "$pub" ~/.ssh/authorized_keys || echo "$pub" >> ~/.ssh/authorized_keys
echo authorized_ok

mkdir -p ~/bin
cat > ~/bin/muzshare-autodeploy.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/projects/MuzShare"
export GIT_SSH_COMMAND="ssh -i $HOME/.ssh/id_rsa -o IdentitiesOnly=yes"
git fetch origin master
local_rev=$(git rev-parse HEAD)
remote_rev=$(git rev-parse origin/master)
if [ "$local_rev" = "$remote_rev" ]; then
  exit 0
fi
echo "$(date -Iseconds) deploying $local_rev -> $remote_rev"
bash scripts/deploy-server.sh >> "$HOME/projects/MuzShare.deploy.log" 2>&1
EOF
chmod +x ~/bin/muzshare-autodeploy.sh

tmp=$(mktemp)
crontab -l 2>/dev/null | grep -v muzshare-autodeploy > "$tmp" || true
echo "*/2 * * * * $HOME/bin/muzshare-autodeploy.sh" >> "$tmp"
crontab "$tmp"
rm -f "$tmp"

echo '--- crontab ---'
crontab -l
echo '--- auth keys ---'
wc -l ~/.ssh/authorized_keys
if [ -f ~/.ssh/github_actions.pub ]; then
  if grep -qf ~/.ssh/github_actions.pub ~/.ssh/authorized_keys; then
    echo old_actions_key_authorized
  else
    echo old_actions_key_NOT_in_authorized
  fi
  cat ~/.ssh/github_actions.pub
fi
