#!/usr/bin/env bash
# Runs inside a disposable Ubuntu container: serve /package as a git
# repository over SSH for the key in /keys/client.pub.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends git openssh-server >/dev/null

useradd --create-home --shell /usr/bin/git-shell git
usermod --password '*' git
install -d -m 700 -o git -g git /home/git/.ssh
install -m 600 -o git -g git /keys/client.pub /home/git/.ssh/authorized_keys

work=$(mktemp -d)
cp -r /package/. "$work"
git -C "$work" init -q -b main
git -C "$work" add .
git -C "$work" -c user.name=ci -c user.email=ci@example.invalid commit -q -m "ssh_pkg"
git -C "$work" tag v1.0.0
git init -q --bare -b main /home/git/ssh_pkg.git
git -C "$work" push -q /home/git/ssh_pkg.git main v1.0.0
chown -R git:git /home/git/ssh_pkg.git

ssh-keygen -A
mkdir -p /run/sshd
exec /usr/sbin/sshd -D -e -o PasswordAuthentication=no
