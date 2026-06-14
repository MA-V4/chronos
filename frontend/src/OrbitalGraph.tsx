import { useEffect, useRef } from 'react';
import { computeOrbitalLayout } from './orbital';
import type { Job } from './api';

interface OrbitalGraphProps {
  jobs: Job[];
}

function statusColor(status: string) {
  if (status === 'running' || status === 'claimed') return { fill: '#ff7a59', glow: 'rgba(255,122,89,0.7)', active: true };
  if (status === 'failed' || status === 'dead_letter' || status === 'orphaned') return { fill: '#e2495e', glow: 'rgba(226,73,94,0.6)', active: false };
  if (status === 'succeeded') return { fill: '#5e7ce2', glow: 'rgba(94,124,226,0.5)', active: false };
  return { fill: '#3a3858', glow: 'rgba(58,56,88,0.3)', active: false };
}

export function OrbitalGraph({ jobs }: OrbitalGraphProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const animRef = useRef<number>(0);
  const sizeRef = useRef({ w: 800, h: 500 });

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ro = new ResizeObserver((entries) => {
      const entry = entries[0];
      const w = Math.floor(entry.contentRect.width);
      const h = Math.floor(entry.contentRect.height);
      canvas.width = w;
      canvas.height = h;
      sizeRef.current = { w, h };
    });
    ro.observe(canvas);

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const startTime = performance.now();

    function draw(now: number) {
      const c = ctx;
      if (!c) return;
      const { w, h } = sizeRef.current;
      const elapsed = (now - startTime) / 1000;
      const sweep = (elapsed * 0.25) % (Math.PI * 2);
      const pulse = Math.sin(elapsed * 2.5) * 0.5 + 0.5;

      const cx = w / 2;
      const cy = h / 2;
      const minDim = Math.min(w, h);
      const baseR = minDim * 0.14;
      const ringSpacing = minDim * 0.18;

      c.clearRect(0, 0, w, h);

      // deep background glow
      const bg = c.createRadialGradient(cx, cy, 0, cx, cy, minDim * 0.5);
      bg.addColorStop(0, 'rgba(94,124,226,0.06)');
      bg.addColorStop(0.5, 'rgba(255,122,89,0.02)');
      bg.addColorStop(1, 'transparent');
      c.fillStyle = bg;
      c.fillRect(0, 0, w, h);

      const { nodes, maxDepth } = computeOrbitalLayout(jobs, baseR, ringSpacing);
      const nodeById = new Map(nodes.map((n) => [n.job.id, n]));
      const ringRadii = Array.from({ length: maxDepth + 1 }, (_, i) => baseR + i * ringSpacing);

      // ── orbit rings ──
      ringRadii.forEach((r, i) => {
        const alpha = Math.max(0.04, 0.15 - i * 0.03);

        c.beginPath();
        c.arc(cx, cy, r, 0, Math.PI * 2);
        c.strokeStyle = `rgba(94,124,226,${alpha})`;
        c.lineWidth = 0.75;
        c.stroke();

        const numTicks = 60;
        for (let t = 0; t < numTicks; t++) {
          const a = (t / numTicks) * Math.PI * 2;
          const major = t % 5 === 0;
          const len = major ? 7 : 3;
          const tickAlpha = major ? alpha * 2.5 : alpha * 1.2;
          c.beginPath();
          c.moveTo(cx + Math.cos(a) * (r - len * 0.5), cy + Math.sin(a) * (r - len * 0.5));
          c.lineTo(cx + Math.cos(a) * (r + len * 0.5), cy + Math.sin(a) * (r + len * 0.5));
          c.strokeStyle = `rgba(94,124,226,${tickAlpha})`;
          c.lineWidth = major ? 1 : 0.5;
          c.stroke();
        }
      });

      // ── radar sweep ──
      const maxR = ringRadii[ringRadii.length - 1] + ringSpacing * 0.5;
      const sweepSpan = Math.PI * 0.55;

      ringRadii.forEach((r, i) => {
        const arcAlpha = Math.max(0.03, 0.18 - i * 0.04);
        c.beginPath();
        c.arc(cx, cy, r, sweep - sweepSpan, sweep);
        c.strokeStyle = `rgba(94,124,226,${arcAlpha})`;
        c.lineWidth = 3;
        c.stroke();
      });

      const sweepGrad = c.createLinearGradient(
        cx, cy,
        cx + Math.cos(sweep) * maxR,
        cy + Math.sin(sweep) * maxR
      );
      sweepGrad.addColorStop(0, 'rgba(94,124,226,0.8)');
      sweepGrad.addColorStop(0.6, 'rgba(94,124,226,0.25)');
      sweepGrad.addColorStop(1, 'transparent');
      c.beginPath();
      c.moveTo(cx, cy);
      c.lineTo(cx + Math.cos(sweep) * maxR, cy + Math.sin(sweep) * maxR);
      c.strokeStyle = sweepGrad;
      c.lineWidth = 1.5;
      c.stroke();

      // ── core ──
      const coreGlow = c.createRadialGradient(cx, cy, 0, cx, cy, 28 + pulse * 6);
      coreGlow.addColorStop(0, 'rgba(244,242,255,0.35)');
      coreGlow.addColorStop(1, 'transparent');
      c.beginPath();
      c.arc(cx, cy, 28 + pulse * 6, 0, Math.PI * 2);
      c.fillStyle = coreGlow;
      c.fill();

      c.beginPath();
      c.arc(cx, cy, 10, 0, Math.PI * 2);
      c.strokeStyle = `rgba(244,242,255,${0.3 + pulse * 0.2})`;
      c.lineWidth = 1;
      c.stroke();

      c.beginPath();
      c.arc(cx, cy, 5, 0, Math.PI * 2);
      c.fillStyle = '#f4f2ff';
      c.fill();

      // ── edges ──
      nodes.forEach((node) => {
        node.job.depends_on.forEach((depId) => {
          const dep = nodeById.get(depId);
          if (!dep) return;
          const x1 = cx + dep.x;
          const y1 = cy + dep.y;
          const x2 = cx + node.x;
          const y2 = cy + node.y;
          const cpx = (x1 + x2) / 2 + (cy - (y1 + y2) / 2) * 0.25;
          const cpy = (y1 + y2) / 2 + (cx - (x1 + x2) / 2) * 0.25;

          c.beginPath();
          c.moveTo(x1, y1);
          c.quadraticCurveTo(cpx, cpy, x2, y2);
          c.strokeStyle = 'rgba(94,124,226,0.2)';
          c.lineWidth = 1;
          c.setLineDash([5, 5]);
          c.stroke();
          c.setLineDash([]);

          const t = 0.85;
          const arrowX = (1 - t) * (1 - t) * x1 + 2 * (1 - t) * t * cpx + t * t * x2;
          const arrowY = (1 - t) * (1 - t) * y1 + 2 * (1 - t) * t * cpy + t * t * y2;
          const angle = Math.atan2(y2 - arrowY, x2 - arrowX);
          c.beginPath();
          c.moveTo(x2 + Math.cos(angle + Math.PI + 0.4) * 8, y2 + Math.sin(angle + Math.PI + 0.4) * 8);
          c.lineTo(x2, y2);
          c.lineTo(x2 + Math.cos(angle + Math.PI - 0.4) * 8, y2 + Math.sin(angle + Math.PI - 0.4) * 8);
          c.strokeStyle = 'rgba(94,124,226,0.35)';
          c.lineWidth = 1;
          c.stroke();
        });
      });

      // ── nodes ──
      nodes.forEach((node) => {
        const px = cx + node.x;
        const py = cy + node.y;
        const { fill, glow, active } = statusColor(node.job.status);
        const p = active ? pulse : 0.6;
        const dotR = active ? 7 + p * 2 : 6;
        const glowR = active ? 30 + p * 14 : 22;

        const g = c.createRadialGradient(px, py, 0, px, py, glowR);
        g.addColorStop(0, glow);
        g.addColorStop(1, 'transparent');
        c.beginPath();
        c.arc(px, py, glowR, 0, Math.PI * 2);
        c.fillStyle = g;
        c.fill();

        c.beginPath();
        c.arc(px, py, dotR + 8, 0, Math.PI * 2);
        c.strokeStyle = fill;
        c.globalAlpha = active ? 0.2 + p * 0.25 : 0.15;
        c.lineWidth = 1;
        c.stroke();
        c.globalAlpha = 1;

        if (active) {
          c.beginPath();
          c.arc(px, py, dotR + 16 + p * 4, 0, Math.PI * 2);
          c.strokeStyle = fill;
          c.globalAlpha = 0.08 + p * 0.07;
          c.lineWidth = 1;
          c.stroke();
          c.globalAlpha = 1;
        }

        c.beginPath();
        c.arc(px, py, dotR, 0, Math.PI * 2);
        c.fillStyle = fill;
        c.fill();

        c.beginPath();
        c.arc(px - dotR * 0.28, py - dotR * 0.28, dotR * 0.32, 0, Math.PI * 2);
        c.fillStyle = 'rgba(255,255,255,0.35)';
        c.fill();

        // label — push away from center
        const dist = Math.sqrt(node.x * node.x + node.y * node.y);
        const nx = node.x / (dist || 1);
        const ny = node.y / (dist || 1);
        const labelDist = dotR + 14;
        const lx = px + nx * labelDist;
        const ly = py + ny * labelDist;

        const anchor = nx > 0.15 ? 'start' : nx < -0.15 ? 'end' : 'middle';
        c.textAlign = anchor as CanvasTextAlign;

        c.fillStyle = active ? fill : 'rgba(196,194,214,0.85)';
        c.font = `${active ? '600' : '500'} 11px "JetBrains Mono", monospace`;
        c.fillText(node.job.name, lx, ly);

        c.fillStyle = 'rgba(111,108,132,0.75)';
        c.font = '9px "JetBrains Mono", monospace';
        c.fillText(node.job.status, lx, ly + 13);

        c.textAlign = 'left';
      });

      animRef.current = requestAnimationFrame(draw);
    }

    animRef.current = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(animRef.current);
      ro.disconnect();
    };
  }, [jobs]);

  return (
    <canvas
      ref={canvasRef}
      style={{ width: '100%', height: '100%', display: 'block' }}
    />
  );
}