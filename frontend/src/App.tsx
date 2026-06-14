import { useEffect, useState } from 'react';
import './theme.css';
import './App.css';
import { fetchJobs, fetchWorkers, type Job, type Worker, type ReplayState } from './api';
import { OrbitalGraph } from './OrbitalGraph';
import { useJobEvents, type JobEventMessage } from './UseJobEvents';
import { Gauge } from './Guage';
import { ChaosPanel } from './ChaosPanel';
import { TimeTravelScrubber } from './TimeTravelScrubber';
import { Sparkline } from './Sparkline';

const POLL_INTERVAL_MS = 3000;

function App() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [workers, setWorkers] = useState<Worker[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [eventFeed, setEventFeed] = useState<JobEventMessage[]>([]);
  const [replayState, setReplayState] = useState<ReplayState | null>(null);

  useJobEvents((event) => {
    setJobs((prev) =>
      prev.map((job) =>
        job.id === event.job_id ? { ...job, status: event.status } : job
      )
    );
    setEventFeed((prev) => [event, ...prev].slice(0, 10));
  });

  useEffect(() => {
    let cancelled = false;
    async function poll() {
      try {
        const [jobsData, workersData] = await Promise.all([fetchJobs(), fetchWorkers()]);
        if (!cancelled) {
          setJobs(jobsData);
          setWorkers(workersData);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : 'fetch failed');
      }
    }
    poll();
    const interval = setInterval(poll, POLL_INTERVAL_MS);
    return () => { cancelled = true; clearInterval(interval); };
  }, []);

  const activeJobs = jobs.filter(
    (j) => j.status !== 'succeeded' && j.status !== 'cancelled' && j.status !== 'dead_letter'
  );
  const aliveWorkers = workers.filter((w) => w.status === 'alive');
  const totalJobs = jobs.length;
  const succeededJobs = jobs.filter((j) => j.status === 'succeeded').length;
  const retriedJobs = jobs.filter((j) => j.retry_count > 0).length;
  const deadLetterJobs = jobs.filter((j) => j.status === 'dead_letter').length;
  const pendingRetryJobs = jobs.filter((j) => j.status === 'pending' && j.retry_count > 0).length;
  const completionRatio = totalJobs === 0 ? 0 : succeededJobs / totalJobs;
  const retryRatio = totalJobs === 0 ? 0 : retriedJobs / totalJobs;

  const displayJobs: Job[] = replayState
    ? replayState.jobs.map((j) => ({
        ...j,
        job_type: 'shell',
        priority: 0,
        max_retries: 0,
        result: null,
        created_at: '',
        started_at: null,
        finished_at: null,
        depends_on: [],
      }))
    : jobs;

  return (
    <div className="grid">

      {/* ── topbar ── */}
      <div className="topbar panel-flat">
        <div className="logo">CHRON<span className="accent">OS</span></div>
        <div className="topbar-meta">
          {error && <div className="error">{error}</div>}
          <div className="topbar-stat">
            <div className="topbar-stat-val"
              style={{ color: activeJobs.length > 0 ? 'var(--signal-running)' : 'var(--text-faint)' }}>
              {activeJobs.length}
            </div>
            <div className="topbar-stat-lbl">Active Tasks</div>
          </div>
          <div className="topbar-divider" />
          <div className="topbar-stat">
            <div className="topbar-stat-val"
              style={{ color: aliveWorkers.length > 0 ? 'var(--signal-idle)' : 'var(--signal-danger)' }}>
              {aliveWorkers.length}/{workers.length}
            </div>
            <div className="topbar-stat-lbl">Nodes Online</div>
          </div>
          <div className="topbar-divider" />
          <div className="topbar-stat">
            <div className="topbar-stat-val"
              style={{ color: deadLetterJobs > 0 ? 'var(--signal-danger)' : 'var(--text-faint)' }}>
              {deadLetterJobs}
            </div>
            <div className="topbar-stat-lbl">Dead Letter</div>
          </div>
          <div className="topbar-divider" />
          <div className="topbar-stat">
            <div className="topbar-stat-val"
              style={{ color: retriedJobs > 0 ? 'var(--signal-running)' : 'var(--text-faint)' }}>
              {retriedJobs}
            </div>
            <div className="topbar-stat-lbl">Retried</div>
          </div>
        </div>
      </div>

      {/* ── left panel ── */}
      <div className="panel left-panel">
        <div className="panel-title">Throughput</div>
        <Sparkline jobs={jobs} />

        <div className="section-sep" />
        <div className="panel-title">Worker Nodes</div>
        {workers.length === 0 ? (
          <div className="placeholder">no workers registered</div>
        ) : (
          <div className="worker-list">
            {workers.map((w) => (
              <div className="worker-cell" key={w.id}>
                <span className="worker-name">
                  <span className={`pulse ${w.status === 'alive' ? 'pulse-idle' : 'pulse-dead'}`} />
                  {w.name}
                </span>
                <span className={`worker-badge ${w.status === 'alive' ? 'badge-alive' : 'badge-dead'}`}>
                  {w.status}
                </span>
              </div>
            ))}
          </div>
        )}

        <div className="section-sep" />
        <div className="panel-title">Retry Pressure</div>
        <Gauge
          value={retryRatio}
          label={`${retriedJobs}/${totalJobs} jobs retried`}
          colorVar="--signal-running"
        />
      </div>

      {/* ── center panel ── */}
      <div className="panel center-panel">
        <div className="panel-title">Dependency Graph · Live</div>
        <div className="orbital-wrap">
          <OrbitalGraph jobs={displayJobs} />
        </div>
        <TimeTravelScrubber onReplay={setReplayState} />
      </div>

      {/* ── right panel ── */}
      <div className="panel right-panel">
        <div className="panel-title">Event Stream</div>
        {eventFeed.length === 0 ? (
          <div className="placeholder">no events yet</div>
        ) : (
          <div className="event-feed">
            {eventFeed.map((e, i) => {
              const isFail = e.status === 'failed' || e.status === 'dead_letter' || e.status === 'orphaned';
              const isLive = e.status === 'running' || e.status === 'claimed';
              return (
                <div
                  className={`feed-item ${isFail ? 'feed-warn' : isLive ? 'feed-active' : ''}`}
                  key={i}
                >
                  <span className="feed-time">{new Date().toLocaleTimeString()}</span>
                  {e.status} {e.name ?? e.job_id.slice(0, 8)}
                </div>
              );
            })}
          </div>
        )}

        <div className="section-sep" />
        <div className="panel-title">Job Status</div>
        <Gauge
          value={completionRatio}
          label={`${succeededJobs}/${totalJobs} complete`}
          colorVar="--signal-idle"
        />
      </div>

      {/* ── bottom strip ── */}
      <div className="bottombar">
        <div className="panel">
          <div className="panel-title">Heartbeat</div>
          <div className="strip-stat">
            <div className={`strip-val ${aliveWorkers.length === workers.length && workers.length > 0 ? 'ok' : 'warn'}`}>
              {aliveWorkers.length}/{workers.length}
            </div>
            <div className="strip-label">nodes alive</div>
          </div>
          <div className="hbar ok">
            <div style={{ width: `${workers.length === 0 ? 0 : (aliveWorkers.length / workers.length) * 100}%` }} />
          </div>
        </div>

        <div className="panel">
          <div className="panel-title">Backoff Queue</div>
          <div className="strip-stat">
            <div className={`strip-val ${pendingRetryJobs > 0 ? 'warn' : ''}`}>
              {pendingRetryJobs}
            </div>
            <div className="strip-label">awaiting retry</div>
          </div>
          <div className="hbar warn">
            <div style={{ width: `${totalJobs === 0 ? 0 : (pendingRetryJobs / totalJobs) * 100}%` }} />
          </div>
        </div>

        <div className="panel">
          <div className="panel-title">Dead Letter</div>
          <div className="strip-stat">
            <div className={`strip-val ${deadLetterJobs > 0 ? 'danger' : ''}`}>
              {deadLetterJobs}
            </div>
            <div className="strip-label">queue size</div>
          </div>
          <div className="hbar danger">
            <div style={{ width: `${totalJobs === 0 ? 0 : (deadLetterJobs / totalJobs) * 100}%` }} />
          </div>
        </div>

        <div className="panel">
          <div className="panel-title">Chaos Status</div>
          <ChaosPanel jobs={jobs} workers={workers} />
        </div>
      </div>

    </div>
  );
}

export default App;