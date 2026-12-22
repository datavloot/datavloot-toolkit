'use client';
import { useState, useEffect, useCallback, useRef } from 'react';

export function useApi(fetchFn, deps = [], refreshInterval = null) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  // Requests can overlap (an interval and a reload); a slow older answer must
  // not replace a newer one.
  const sent = useRef(0);
  const applied = useRef(0);

  const load = useCallback(async () => {
    const request = ++sent.current;
    try {
      setError(null);
      const result = await fetchFn();
      if (request < applied.current) return;
      applied.current = request;
      setData(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, deps);

  useEffect(() => {
    load();

    if (refreshInterval) {
      const interval = setInterval(load, refreshInterval);
      return () => clearInterval(interval);
    }
  }, [load, refreshInterval]);

  return { data, loading, error, reload: load };
}

export function formatDuration(seconds) {
  if (!seconds) return '—';
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`;
}

export function formatTimestamp(ts) {
  if (!ts) return '—';
  // Dagster's times are seconds since 1970. Elementary's are UTC, as text that
  // does not say so: without the Z a browser reads them as its own local time.
  const date = new Date(typeof ts === 'number' ? ts * 1000 : ts.replace(/[T ]([\d:.]+)$/, 'T$1Z'));
  const now = new Date();
  const diff = (now - date) / 1000;

  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}
