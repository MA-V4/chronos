import { useState, useEffect, useRef, useCallback } from 'react';
import { fetchReplayRange, fetchReplay, type ReplayState } from './api';

interface TimeTravelScrubberProps {
  onReplay: (state: ReplayState | null) => void;
}

export function TimeTravelScrubber({ onReplay }: TimeTravelScrubberProps) {
  const [range, setRange] = useState<{ earliest: string; latest: string } | null>(null);
  const [position, setPosition] = useState(1); // 0-1, 1 = now (live)
  const [isActive, setIsActive] = useState(false);
  const [currentTime, setCurrentTime] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    fetchReplayRange()
      .then(setRange)
      .catch(() => setRange(null));
  }, []);

  const interpolateTime = useCallback((pos: number, earliest: string, latest: string): string => {
    const start = new Date(earliest).getTime();
    const end = new Date(latest).getTime();
    const t = start + (end - start) * pos;
    return new Date(t).toISOString();
  }, []);

  async function handleScrub(pos: number) {
    if (!range) return;
    setPosition(pos);

    if (pos >= 0.999) {
      // at the rightmost position — return to live
      setIsActive(false);
      setCurrentTime(null);
      onReplay(null);
      return;
    }

    setIsActive(true);
    const time = interpolateTime(pos, range.earliest, range.latest);
    setCurrentTime(time);

    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(async () => {
      setLoading(true);
      try {
        const state = await fetchReplay(time);
        onReplay(state);
      } catch {
        // silently fail — keep showing last state
      } finally {
        setLoading(false);
      }
    }, 120);
  }

  if (!range) return null;

  const earliestDate = new Date(range.earliest);
  const latestDate = new Date(range.latest);

  return (
    <div className="scrubber-wrap">
      <div className="scrubber-header">
        {isActive ? (
          <span className="scrubber-mode-active">
            ⏪ TIME TRAVEL{loading ? ' · fetching...' : ''}
          </span>
        ) : (
          <span className="scrubber-mode-live">● LIVE</span>
        )}
        {currentTime && (
          <span className="scrubber-time">
            {new Date(currentTime).toLocaleTimeString()} UTC
          </span>
        )}
        {isActive && (
          <button className="scrubber-reset" onClick={() => handleScrub(1)}>
            return to live
          </button>
        )}
      </div>
      <div className="scrubber-track">
        <span className="scrubber-bound">
          {earliestDate.toLocaleTimeString()}
        </span>
        <input
          type="range"
          min={0}
          max={1000}
          value={Math.round(position * 1000)}
          onChange={(e) => handleScrub(Number(e.target.value) / 1000)}
          className="scrubber-input"
        />
        <span className="scrubber-bound">now</span>
      </div>
    </div>
  );
}