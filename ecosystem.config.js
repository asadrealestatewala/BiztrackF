// PM2 apps use default pm2 logs (~/.pm2/logs) so rebuilds can't break spawning.
// Deploys reload these without downtime: see scripts/switch-over.sh.
module.exports = {
  apps: [
    {
      name: 'biztrack-backend',
      script: 'start.sh',
      interpreter: 'bash',
      cwd: './backend',
      instances: 1,
      exec_mode: 'fork',
      env: {
        NODE_ENV: 'production',
        PYTHONUNBUFFERED: '1',
        PATH: `${process.env.HOME}/.local/bin:${process.env.PATH}`,
      },
      time: true,
      autorestart: true,
      max_restarts: 10,
      min_uptime: '10s',
      watch: false,
      max_memory_restart: '1G',
      kill_timeout: 10000,
    },
    {
      // Runs the release that scripts/switch-over.sh points this link at.
      // Two cluster instances let `pm2 reload` swap them one at a time, so
      // the site keeps answering during a deploy.
      name: 'biztrack-frontend',
      script: 'server.js',
      cwd: './.deploy/frontend-current',
      instances: 2,
      exec_mode: 'cluster',
      // Wait for a new instance to listen before stopping the old one, and
      // give in-flight requests time to finish.
      listen_timeout: 30000,
      kill_timeout: 15000,
      env: {
        NODE_ENV: 'production',
        PORT: 3000,
        HOSTNAME: '0.0.0.0',
      },
      time: true,
      autorestart: true,
      max_restarts: 10,
      min_uptime: '10s',
      watch: false,
      max_memory_restart: '1G',
    },
  ],
};
