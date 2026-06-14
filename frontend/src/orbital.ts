import type { Job } from './api';

export interface OrbitalNode {
  job: Job;
  depth: number;
  angle: number; // radians
  x: number;
  y: number;
}

export interface OrbitalLayout {
  nodes: OrbitalNode[];
  maxDepth: number;
}

/**
 * Compute each job's depth: jobs with no dependencies (or whose
 * dependencies aren't present in this job set) are depth 0. Otherwise
 * depth is 1 + max(depth of dependencies).
 *
 * Cycles shouldn't occur (the backend rejects them at submission), but
 * as a safety net, depth is capped to avoid infinite recursion.
 */
function computeDepths(jobs: Job[]): Map<string, number> {
  const byId = new Map(jobs.map((j) => [j.id, j]));
  const depths = new Map<string, number>();

  function depthOf(id: string, seen: Set<string>): number {
    if (depths.has(id)) return depths.get(id)!;
    if (seen.has(id)) return 0; // cycle guard

    const job = byId.get(id);
    if (!job || job.depends_on.length === 0) {
      depths.set(id, 0);
      return 0;
    }

    const nextSeen = new Set(seen).add(id);
    let maxDepParentDepth = -1;
    for (const depId of job.depends_on) {
      if (!byId.has(depId)) continue; // dependency outside this set
      maxDepParentDepth = Math.max(maxDepParentDepth, depthOf(depId, nextSeen));
    }

    const depth = maxDepParentDepth === -1 ? 0 : maxDepParentDepth + 1;
    depths.set(id, depth);
    return depth;
  }

  for (const job of jobs) {
    depthOf(job.id, new Set());
  }

  return depths;
}

/**
 * Lay out jobs on concentric rings by dependency depth, spreading jobs
 * within each ring evenly by angle. ringSpacing controls the radius
 * step between depths; baseRadius is the innermost ring's radius.
 */
export function computeOrbitalLayout(
  jobs: Job[],
  baseRadius: number,
  ringSpacing: number
): OrbitalLayout {
  const depths = computeDepths(jobs);

  const byDepth = new Map<number, Job[]>();
  let maxDepth = 0;
  for (const job of jobs) {
    const d = depths.get(job.id) ?? 0;
    maxDepth = Math.max(maxDepth, d);
    if (!byDepth.has(d)) byDepth.set(d, []);
    byDepth.get(d)!.push(job);
  }

  const nodes: OrbitalNode[] = [];
  for (const [depth, jobsAtDepth] of byDepth) {
    const radius = baseRadius + depth * ringSpacing;
    const count = jobsAtDepth.length;
    jobsAtDepth.forEach((job, i) => {
      // offset starting angle per ring so nodes don't all line up radially
      const angleOffset = (depth * Math.PI) / 5;
      const angle = angleOffset + (2 * Math.PI * i) / count;
      nodes.push({
        job,
        depth,
        angle,
        x: Math.cos(angle) * radius,
        y: Math.sin(angle) * radius,
      });
    });
  }

  return { nodes, maxDepth };
}