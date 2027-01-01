// Loads the keys from .env and the workflows from this folder into n8n. Runs each time n8n starts.
// "node setup.js check" only looks for missing keys.
const { execFileSync } = require('child_process');
const fs = require('fs');

const needed = ['SERVICE_TOKEN', 'TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID', 'HUBSPOT_SERVICE_KEY', 'AI_API_KEY'];
const missing = needed.filter((name) => !(process.env[name] || '').trim());
if (missing.length) {
  console.error(`\nThese are empty in .env: ${missing.join(', ')}\nFill them in, then run docker compose up again.\n`);
  process.exit(1);
}
if (process.argv[2] === 'check') process.exit(0);
const env = (name) => process.env[name].trim();

const credentials = [
  { id: 'inquiryService01', name: 'Inquiry service', type: 'httpHeaderAuth',
    data: { name: 'X-Service-Token', value: env('SERVICE_TOKEN') } },
  { id: 'inquiryHubSpot01', name: 'HubSpot service key', type: 'httpBearerAuth',
    data: { token: env('HUBSPOT_SERVICE_KEY') } },
  { id: 'inquiryTelegram1', name: 'Telegram bot', type: 'telegramApi',
    data: { accessToken: env('TELEGRAM_BOT_TOKEN'), baseUrl: 'https://api.telegram.org' } },
];

const file = '/tmp/credentials.json';
fs.writeFileSync(file, JSON.stringify(credentials), { mode: 0o600 });
try {
  // n8n encrypts them when it stores them.
  execFileSync('n8n', ['import:credentials', `--input=${file}`], { stdio: 'inherit' });
} finally {
  fs.unlinkSync(file);
}
execFileSync('n8n', ['import:workflow', '--separate', '--input=/setup/workflows'], { stdio: 'inherit' });

// Publishing switches them on. A workflow must be on before another one that calls it.
for (const name of ['3-save', '2-approval', '1-intake', '4-sweep', '5-daily-check']) {
  const { id } = JSON.parse(fs.readFileSync(`/setup/workflows/${name}.json`, 'utf8'));
  execFileSync('n8n', ['publish:workflow', `--id=${id}`], { stdio: 'inherit' });
}
