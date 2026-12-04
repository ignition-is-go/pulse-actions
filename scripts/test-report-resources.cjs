const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { promisify } = require('node:util');
const execFile = promisify(require('node:child_process').execFile);
const test = require('node:test');

const reporter = path.resolve(__dirname, '../actions/report-resources/report.cjs');

test('concurrent reports expose only capacities and preserve workspace freshness', async (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'private-runner-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const workspace = path.join(root, 'private-workspace');
  fs.mkdirSync(workspace);
  const artifact = path.join(workspace, 'target');
  fs.writeFileSync(artifact, 'compiled fixture');
  const stamp = (p) => fs.statSync(p, { bigint: true }).mtimeNs;
  const original = [stamp(workspace), stamp(artifact)];
  const output = /^## Runner resources\n\n```text\nlogical_processors=\d+\ntotal_memory_bytes=\d+\nfree_memory_bytes=\d+\ntotal_disk_bytes=\d+\navailable_disk_bytes=\d+\n```\n$/;
  async function observe(index) {
    const summary = path.join(root, 'private-summary-' + index);
    const opts = {
      cwd: workspace,
      env: { ...process.env, GITHUB_STEP_SUMMARY: summary, RUNNER_ARCH: 'private-architecture' },
    };
    const { stdout, stderr } = await execFile(process.execPath, [reporter], opts);
    assert.match(stdout, output);
    assert.equal(stderr, '');
    assert.equal(fs.readFileSync(summary, 'utf8'), stdout);
    assert.deepEqual([stamp(workspace), stamp(artifact)], original);
    assert.deepEqual(fs.readdirSync(workspace), ['target']);
  }
  await observe(0);
  await Promise.all([observe(1), observe(2)]);
  await assert.rejects(execFile(process.execPath, [reporter], {
    cwd: workspace, env: { ...process.env, GITHUB_STEP_SUMMARY: root },
  }), (error) => error.stdout === '' && error.stderr === 'Unable to report runner resource capacities.\n');
});
