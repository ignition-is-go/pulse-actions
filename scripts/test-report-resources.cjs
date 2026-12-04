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

test('Cargo reuses a restored compiler artifact during repeated resource reports', async (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'runner-cargo-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  fs.writeFileSync(path.join(root, 'Cargo.toml'),
    '[package]\nname="report_fixture"\nversion="0.1.0"\nedition="2021"\n[lib]\npath="lib.rs"\n');
  fs.writeFileSync(path.join(root, 'lib.rs'), 'pub const VALUE: u8 = 1;\n');
  const target = path.join(root, 'target');
  const opts = { cwd: root, env: {
    ...process.env, CARGO_TARGET_DIR: target, RUSTC_WRAPPER: '', RUSTC_WORKSPACE_WRAPPER: '',
  } };
  async function checkFresh(expected) {
    const { stdout } = await execFile('cargo', ['build', '--offline', '--message-format=json'], opts);
    const artifacts = stdout.trim().split('\n').map(line => JSON.parse(line))
      .filter(msg => msg.reason === 'compiler-artifact' && msg.target.name === 'report_fixture');
    assert.equal(artifacts.length, 1);
    assert.equal(artifacts[0].fresh, expected);
  }
  await checkFresh(false);
  const archive = path.join(root, 'warm.tar');
  await execFile('tar', ['--format=pax', '-cf', archive, 'target'], opts);
  fs.rmSync(target, { recursive: true });
  await execFile('tar', ['-xf', archive], opts);
  await checkFresh(true);
  async function report(i) {
    await execFile(process.execPath, [reporter], { ...opts,
      env: { ...opts.env, GITHUB_STEP_SUMMARY: path.join(root, 'summary-' + i) } });
  }
  await Promise.all([report(0), report(1), checkFresh(true)]);
  await checkFresh(true);
});
