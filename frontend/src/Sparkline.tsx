import type { Job } from './api';

interface SparklineProps {
  jobs: Job[];
  buckets?: number;
  windowMinutes?: number;
}

export function Sparkline({ jobs, buckets = 12, windowMinutes = 10 }: SparklineProps) {
  const now = Date.now();
  const windowMs = windowMinutes * 60 * 1000;
  const bucketMs = windowMs / buckets;

  // count succeeded jobs per time bucket
  const counts = Array(buckets).fill(0);
  for (const job of jobs) {
    if (job.status !== 'succeeded' || !job.finished_at) continue;
    const age = now - new Date(job.finished_at).getTime();
    if (age > windowMs) continue;
    const bucket = Math.floor((windowMs - age) / bucketMs);
    if (bucket >= 0 && bucket < buckets) counts[bucket]++;
  }

  const max = Math.max(...counts, 1);

  return (
    <div className="sparkline-wrap">
      <div className="sparkline">
        {counts.map((count, i) => (
          <div
            key={i}
            className={`spark-bar ${count > 0 ? 'spark-bar-active' : ''}`}
            style={{ height: `${(count / max) * 100}%` }}
            title={`${count} jobs`}
          />
        ))}
      </div>
      <div className="sparkline-meta">
        <span>last {windowMinutes}min</span>
        <span>{jobs.filter((j) => j.status === 'succeeded').length} total completed</span>
      </div>
    </div>
  );
}