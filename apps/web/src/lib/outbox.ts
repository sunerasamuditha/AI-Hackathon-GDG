import Dexie, { type Table } from "dexie";

/** A field report waiting for signal. Stored in IndexedDB so it survives closing the app. */
export interface QueuedReport {
  id?: number;
  createdAt: number;
  tankId: string;
  tankLabel: string;
  payload: Record<string, unknown>;
  attempts: number;
}

class OutboxDb extends Dexie {
  reports!: Table<QueuedReport, number>;
  constructor() {
    super("ellanga-field");
    this.version(1).stores({ reports: "++id, createdAt" });
  }
}

const db = new OutboxDb();
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((fn) => fn());

export function onOutboxChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export async function queueReport(report: Omit<QueuedReport, "id" | "attempts" | "createdAt">): Promise<void> {
  await db.reports.add({ ...report, createdAt: Date.now(), attempts: 0 });
  notify();
}

export async function pendingReports(): Promise<QueuedReport[]> {
  try {
    return await db.reports.orderBy("createdAt").toArray();
  } catch {
    return []; // IndexedDB can be unavailable (private mode); the form still works online
  }
}

let flushing = false;

/** Send queued reports in order. Stops at the first network failure and keeps the rest for later. */
export async function flushOutbox(send: (r: QueuedReport) => Promise<void>, onSent?: (r: QueuedReport) => void): Promise<number> {
  if (flushing || !navigator.onLine) return 0;
  flushing = true;
  let sent = 0;
  try {
    for (const r of await pendingReports()) {
      try {
        await send(r);
      } catch (err) {
        if (err instanceof TypeError) break; // still offline
        // The server refused it (for example the tank no longer exists): drop it after three tries.
        if (r.attempts >= 2) await db.reports.delete(r.id!);
        else await db.reports.update(r.id!, { attempts: r.attempts + 1 });
        continue;
      }
      await db.reports.delete(r.id!);
      sent += 1;
      onSent?.(r);
    }
  } finally {
    flushing = false;
    notify();
  }
  return sent;
}
