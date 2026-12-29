// One-time setup, safe to run again: saves the credentials the workflows use and imports the workflows.
//   docker compose exec n8n node /setup/setup.js
// The credential ids match the ones in the workflow files, so nothing has to be picked by hand.
const { execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const env = process.env;
const credentials = [
  { id: 'leadflowDbCred01', name: 'LeadFlow DB', type: 'postgres', data: {
    host: env.DB_POSTGRESDB_HOST || 'postgres', port: Number(env.DB_POSTGRESDB_PORT || 5432), database: 'leadflow',
    user: env.DB_POSTGRESDB_USER, password: env.DB_POSTGRESDB_PASSWORD || '', ssl: 'disable' } },
  { id: 'leadflowSmtp0001', name: 'LeadFlow SMTP', type: 'smtp', data: {
    host: env.SMTP_HOST || 'mailpit', port: Number(env.SMTP_PORT || 1025), secure: env.SMTP_SECURE === 'true',
    disableStartTls: !env.SMTP_USER, user: env.SMTP_USER || '', password: env.SMTP_PASSWORD || '' } },
  { id: 'leadflowImap0001', name: 'LeadFlow IMAP', type: 'imap', data: {
    host: env.IMAP_HOST || 'localhost', port: Number(env.IMAP_PORT || 993), secure: true,
    user: env.IMAP_USER || '', password: env.IMAP_PASSWORD || '' } },
];

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'leadflow-'));
const file = path.join(dir, 'credentials.json');
try {
  fs.writeFileSync(file, JSON.stringify(credentials), { mode: 0o600 });
  const n8n = (...args) => execFileSync('n8n', args, { stdio: 'inherit' });
  n8n('import:credentials', `--input=${file}`);
  n8n('import:workflow', '--separate', `--input=${env.WORKFLOWS_DIR || '/workflows'}`);
} finally {
  fs.rmSync(dir, { recursive: true, force: true }); // n8n keeps its own encrypted copy
}
