import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const hook = fileURLToPath(new URL('../scripts/check-preview.cjs', import.meta.url));
function run(url, mock = '', profile = 'preview') {
  const result = spawnSync(process.execPath, [hook], {
    env: {
      ...process.env,
      EAS_BUILD_PROFILE: profile,
      EXPO_PUBLIC_API_URL: url,
      EXPO_PUBLIC_MOCK_API_URL: mock,
    },
  });
  assert.ifError(result.error);
  return result.status;
}

test('preview requires an HTTPS origin reachable beyond the device itself', () => {
  assert.equal(run('https://gateway.example.org:8443/'), 0);
  for (const url of ['', 'http://gateway.example.org', 'https://127.0.0.1', 'https://[::1]',
    'https://localhost:8000', 'https://gateway.example.org/api/v1', 'https://user:pass@gateway.example.org']) {
    assert.notEqual(run(url), 0, url);
  }
  assert.notEqual(run('https://gateway.example.org', 'https://mock.example.org'), 0);
  assert.equal(run('http://127.0.0.1:8000', '', 'development'), 0);
});
