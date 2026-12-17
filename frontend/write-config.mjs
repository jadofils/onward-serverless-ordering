// Runs in the Amplify build. Writes frontend/config.js from the branch's environment variables,
// which the SAM template sets (API URL, Cognito client ID and sign-in domain). These are public
// values that every browser needs; no secret is ever written here.
import { writeFileSync } from 'node:fs';

const keys = {
  apiUrl: 'ONWARD_API_URL',
  region: 'ONWARD_REGION',
  clientId: 'ONWARD_USER_POOL_CLIENT_ID',
  authDomain: 'ONWARD_AUTH_DOMAIN',
  environment: 'ONWARD_ENVIRONMENT',
};

const config = {};
for (const [name, variable] of Object.entries(keys)) {
  const value = process.env[variable];
  if (!value) {
    console.error(`Missing environment variable ${variable}`);
    process.exit(1);
  }
  config[name] = value;
}

writeFileSync(new URL('./config.js', import.meta.url), `window.ONWARD_CONFIG = ${JSON.stringify(config)};\n`);
console.log('Wrote frontend/config.js for environment', config.environment);
