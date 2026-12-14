import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import configure from '../app.config.js';

test('Android push requires Firebase client for the exact installed package', () => {
  const dir = mkdtempSync(join(tmpdir(), 'mydoc-test-'));
  try {
    const config = { android: { package: 'kz.mydoc.app' } };
    const file = join(dir, 'google-services.json');
    delete process.env.MYDOC_CARE_WEB;
    delete process.env.MYDOC_ANDROID_PREVIEW;
    delete process.env.GOOGLE_SERVICES_JSON;
    assert.equal(configure({ config }).extra.androidPush, false);
    process.env.GOOGLE_SERVICES_JSON = file;
    writeFileSync(file, JSON.stringify({ client: [
      { client_info: { android_client_info: { package_name: config.android.package } } },
    ] }));
    assert.equal(configure({ config }).extra.androidPush, true);
    assert.equal(configure({ config }).android.googleServicesFile, file);
    process.env.MYDOC_ANDROID_PREVIEW = '1';
    assert.throws(() => configure({ config }), /kz.mydoc.app.preview/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
