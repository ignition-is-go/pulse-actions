const fs = require('node:fs');
const os = require('node:os');

try {
  const disk = fs.statfsSync('.', { bigint: true });
  const report = [
    '## Runner resources',
    '',
    '```text',
    `logical_processors=${os.cpus().length}`,
    `total_memory_bytes=${os.totalmem()}`,
    `free_memory_bytes=${os.freemem()}`,
    `total_disk_bytes=${disk.blocks * disk.bsize}`,
    `available_disk_bytes=${disk.bavail * disk.bsize}`,
    '```',
    '',
  ].join('\n');
  fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, report);
  process.stdout.write(report);
} catch {
  process.stderr.write('Unable to report runner resource capacities.\n');
  process.exitCode = 1;
}
