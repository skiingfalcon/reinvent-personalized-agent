import { WorkshopConfig } from './config';

/**
 * Builds the `mainSteps` array for the Code Editor bootstrap SSM document,
 * ported from `static/cfn/code-editor.yaml` (CodeEditorSSMDoc).
 *
 * DELIBERATELY OMITTED vs the legacy template:
 *  - `StreamDeployLogToCloudWatch` and `DeployHomeBuyingDemo`. The application
 *    is now provisioned by the App stack (visible to CloudFormation / Workshop
 *    Studio), so the IDE no longer runs `deploy.sh all` in a detached process.
 *    The toolchain (Python 3.13, Node, Docker, uv) is still installed so the
 *    participant can run the inner-loop `deploy.sh api|frontend|agentcore`.
 *
 * Only the AL2023 path is emitted here (the workshop default OS). The Ubuntu
 * `apt`-preconditioned steps from the template are omitted for brevity; add them
 * back if the workshop ever ships an Ubuntu image.
 */
export function codeEditorSteps(cfg: WorkshopConfig, homeFolder: string): any[] {
  const user = cfg.codeEditorUser;
  return [
    {
      name: 'InstallCloudWatchAgent',
      action: 'aws:configurePackage',
      inputs: { name: 'AmazonCloudWatchAgent', action: 'Install' },
    },
    {
      name: 'InstallBasePackagesDnf',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 300,
        runCommand: [
          '#!/bin/bash',
          'set -euo pipefail',
          'dnf install -y --allowerasing curl gnupg whois argon2 unzip zip tar gzip nginx openssl jq',
        ],
      },
    },
    {
      name: 'AddUserDnf',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 300,
        runCommand: [
          '#!/bin/bash',
          'set -euo pipefail',
          `echo 'Adding user: ${user}'`,
          `adduser -c '' ${user} || true`,
          `passwd -l ${user} || true`,
          `usermod -aG wheel ${user}`,
          "sed -i 's/# %wheel/%wheel/g' /etc/sudoers",
          // Passwordless sudo — workshop posture, so participants aren't prompted.
          `echo '${user} ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/91-workshop-user`,
        ],
      },
    },
    {
      name: 'UpdateProfile',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 300,
        runCommand: [
          '#!/bin/bash',
          'set -euo pipefail',
          'echo LANG=en_US.utf-8 >> /etc/environment',
          'echo LC_ALL=en_US.UTF-8 >> /etc/environment',
          `echo 'PATH=$PATH:/home/${user}/.local/bin' >> /home/${user}/.bashrc`,
          `echo 'export PATH' >> /home/${user}/.bashrc`,
          `echo 'export AWS_REGION={{ Region }}' >> /home/${user}/.bashrc`,
          `chown -R ${user}:${user} /home/${user}`,
        ],
      },
    },
    {
      name: 'InstallAWSCLI',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 300,
        runCommand: [
          '#!/bin/bash',
          'set -euo pipefail',
          `sudo -u ${user} curl -fsSL https://awscli.amazonaws.com/awscli-exe-linux-$(uname -m).zip -o /tmp/aws-cli.zip`,
          'unzip -q -d /tmp /tmp/aws-cli.zip',
          'sudo /tmp/aws/install',
          'rm -rf /tmp/aws',
          'aws --version',
        ],
      },
    },
    {
      name: 'InstallKiroCLI',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 300,
        runCommand: [
          '#!/bin/bash',
          `sudo -u ${user} curl -fsSL https://cli.kiro.dev/install -o /tmp/kiro_cli_install.sh`,
          `sudo -u ${user} bash /tmp/kiro_cli_install.sh 2>&1`,
          `sudo -i -u ${user} kiro-cli --version || true`,
        ],
      },
    },
    {
      // AL2023 ships Python 3.9; the codebase targets py312+. Do NOT repoint
      // /usr/bin/python3 (dnf depends on it) — /usr/local/bin precedes it.
      name: 'InstallPythonLatestDnf',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 600,
        runCommand: [
          '#!/bin/bash',
          'dnf install -y python3.13 python3.13-pip python3.13-devel 2>&1 || dnf install -y python3.11 python3.11-pip 2>&1 || true',
          'ln -sf "$(command -v python3.13 || command -v python3.11)" /usr/local/bin/python3 2>/dev/null || true',
          'ln -sf "$(command -v pip3.13 || command -v pip3.11)" /usr/local/bin/pip3 2>/dev/null || true',
          '/usr/local/bin/pip3 install --upgrade pip boto3 2>&1 || true',
          '/usr/local/bin/python3 --version || echo "WARN modern python unavailable"',
          'exit 0',
        ],
      },
    },
    {
      // Required by the inner-loop `deploy.sh frontend` (vite build).
      name: 'InstallNodeDnf',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 600,
        runCommand: [
          '#!/bin/bash',
          'dnf install -y nodejs20 nodejs20-npm 2>&1 || dnf install -y nodejs npm 2>&1 || true',
          'node --version || echo "WARN node unavailable"',
          'npm --version || true',
          'exit 0',
        ],
      },
    },
    {
      // Required as a Docker-compatible builder for reproducible CDK assets.
      name: 'InstallDockerDnf',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 600,
        runCommand: [
          '#!/bin/bash',
          'dnf install -y docker 2>&1 || true',
          'systemctl enable --now docker 2>&1 || true',
          `usermod -aG docker ${user} || true`,
          'docker --version || echo "WARN docker unavailable"',
          'exit 0',
        ],
      },
    },
    {
      name: 'InstallUvDnf',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 300,
        runCommand: [
          '#!/bin/bash',
          // System-wide (not per-user): the CDK app's agent bundler shells out to
          // `uv`, and the automated first deploy runs as root with PATH reset to
          // /usr/local/bin:/usr/bin:/bin — a ~/.local/bin install is invisible
          // there and CDK silently falls back to Docker bundling.
          'curl -fsSL https://astral.sh/uv/install.sh -o /tmp/uv_install.sh || true',
          'UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh /tmp/uv_install.sh 2>&1 || true',
          '/usr/local/bin/uv --version || echo "WARN uv unavailable — agent bundling will use Docker"',
          'exit 0',
        ],
      },
    },
    {
      name: 'InstallGitDnf',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 300,
        runCommand: ['#!/bin/bash', 'set -euo pipefail', 'dnf install -y git'],
      },
    },
    {
      name: 'ConfigureGit',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 300,
        runCommand: [
          '#!/bin/bash',
          'set -euo pipefail',
          `sudo -u ${user} git config --global user.email "participant@example.com"`,
          `sudo -u ${user} git config --global user.name "Workshop Participant"`,
          `sudo -u ${user} git config --global init.defaultBranch "main"`,
          'git --version',
        ],
      },
    },
    {
      // The App stack now provisions the demo; the IDE only needs the source in
      // place for the participant's inner loop. Assets are unzipped from S3.
      name: 'DownloadAssets',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 600,
        runCommand: [
          '#!/bin/bash',
          'set -euo pipefail',
          `if [ -z "{{ AssetZipS3Path }}" ]; then echo "No assets"; else ` +
            `mkdir -p ${homeFolder} && chown -R ${user}:${user} ${homeFolder}; ` +
            `aws s3 cp s3://{{ AssetZipS3Path }} /tmp/asset.zip; ` +
            `unzip -o /tmp/asset.zip -d ${homeFolder}; ` +
            `chown -R ${user}:${user} ${homeFolder}; ` +
            `sudo -u ${user} git -C ${homeFolder} init || true; ` +
            `sudo -u ${user} git -C ${homeFolder} add . || true; ` +
            `sudo -u ${user} git -C ${homeFolder} commit -m 'Initial commit' || true; ` +
          `fi`,
        ],
      },
    },
    {
      name: 'InstallCodeEditor',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 600,
        runCommand: [
          '#!/bin/bash',
          'set -euo pipefail',
          `export CodeEditorUser=${user}`,
          'curl -fsSL https://code-editor.amazonaws.com/content/code-editor-server/dist/aws-workshop-studio/install.sh | bash -s -- 2>&1 || { echo "Code Editor installation failed"; exit 1; }',
        ],
      },
    },
    {
      name: 'ConfigureNginx',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 600,
        runCommand: [
          '#!/bin/bash',
          'set -euo pipefail',
          // nginx reverse-proxies / → the Code Editor server on :8080.
          'cat > /etc/nginx/conf.d/code-editor.conf <<EOF\n' +
            'server {\n' +
            '    listen 80;\n' +
            '    listen [::]:80;\n' +
            '    server_name *.cloudfront.net;\n' +
            '    proxy_set_header Host \\$host;\n' +
            '    proxy_set_header X-Real-IP \\$remote_addr;\n' +
            '    proxy_set_header X-Forwarded-For \\$proxy_add_x_forwarded_for;\n' +
            '    proxy_set_header X-Forwarded-Proto \\$scheme;\n' +
            '    proxy_set_header Upgrade \\$http_upgrade;\n' +
            '    proxy_set_header Connection "upgrade";\n' +
            '    proxy_buffering off;\n' +
            '    location / {\n' +
            '        proxy_pass http://localhost:8080/;\n' +
            '    }\n' +
            '}\n' +
            'EOF',
          'systemctl enable nginx 2>&1',
          'systemctl restart nginx',
          'nginx -t 2>&1',
        ],
      },
    },
    {
      name: 'ConfigureAuthToken',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 600,
        runCommand: [
          '#!/bin/bash',
          'set -euo pipefail',
          `sudo -u ${user} mkdir -p /home/${user}/.code-editor-server/data`,
          `echo -n "{{ CodeEditorPassword }}" > /home/${user}/.code-editor-server/data/token`,
          `chown -R ${user}:${user} /home/${user}/.code-editor-server`,
        ],
      },
    },
    {
      name: 'ConfigureCodeEditor',
      action: 'aws:runShellScript',
      inputs: {
        timeoutSeconds: 600,
        runCommand: [
          '#!/bin/bash',
          'set -euo pipefail',
          `sudo -i -u ${user} mkdir -p /home/${user}/.code-editor-server/data/User`,
          `touch /home/${user}/.hushlogin`,
          `mkdir -p ${homeFolder} && chown -R ${user}:${user} ${homeFolder}`,
          `cat > /home/${user}/.code-editor-server/data/User/settings.json <<EOF\n` +
            '{\n' +
            '  "aws.telemetry": false,\n' +
            '  "extensions.autoUpdate": false,\n' +
            '  "telemetry.telemetryLevel": "off",\n' +
            '  "security.workspace.trust.enabled": false,\n' +
            '  "workbench.startupEditor": "none",\n' +
            `  "terminal.integrated.cwd": "${homeFolder}"\n` +
            '}\n' +
            'EOF',
          `chown -R ${user}:${user} /home/${user}`,
          `systemctl enable --now code-editor@${user}`,
          `systemctl restart code-editor@${user}`,
          `sudo -i -u ${user} code-editor-server -v || true`,
        ],
      },
    },
  ];
}
