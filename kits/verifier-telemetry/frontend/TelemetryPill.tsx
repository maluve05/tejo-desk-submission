'use client';

import React, { useState } from 'react';

export interface ClaimCheckItem {
  claim_id: string;
  metric_name: string;
  passed: boolean;
  claimed_value: number;
  expected_value?: number | null;
  unit?: string;
  source_ids?: string[];
  reason?: string;
}

export interface AuditResultData {
  passed: boolean;
  checks: ClaimCheckItem[];
  pass_rate: number;
  rewrites_used: number;
  fell_back_to_deterministic: boolean;
}

export interface TelemetrySnapshotData {
  latency_ms: number;
  model: string;
  input_tokens: number;
  output_tokens: number;
  rewrites_used: number;
  pass_rate: number;
  status: 'verified' | 'rewritten' | 'fallback';
}

export interface TelemetryPillProps {
  telemetry: TelemetrySnapshotData;
  audit: AuditResultData;
}

const STATUS_LABEL: Record<TelemetrySnapshotData['status'], string> = {
  verified: 'Verified',
  rewritten: 'Rewritten & Verified',
  fallback: 'Deterministic Fallback',
};

const STATUS_COLOR: Record<TelemetrySnapshotData['status'], string> = {
  verified: '#15803d',
  rewritten: '#b45309',
  fallback: '#1d4ed8',
};

export function TelemetryPill({ telemetry, audit }: TelemetryPillProps) {
  const [open, setOpen] = useState(false);
  const accent = STATUS_COLOR[telemetry.status];
  const passPct = Math.round(audit.pass_rate * 100);

  return (
    <div className="relative inline-block font-sans text-xs">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={open}
        className="inline-flex items-center gap-2 rounded-full border px-3 py-1 font-medium shadow-sm"
        style={{ borderColor: accent, color: '#0f172a', backgroundColor: '#ffffff' }}
      >
        <span
          aria-hidden="true"
          style={{
            width: 8,
            height: 8,
            borderRadius: '9999px',
            backgroundColor: accent,
            display: 'inline-block',
          }}
        />
        <span>{STATUS_LABEL[telemetry.status]}</span>
        <span>{`${Math.round(telemetry.latency_ms)} ms`}</span>
        <span>{`${passPct}% claims`}</span>
        <span>{open ? '▲' : '▼'}</span>
      </button>

      {open && (
        <div
          className="absolute right-0 z-50 mt-2 w-80 rounded-lg border bg-white p-3 shadow-lg"
          style={{ borderColor: '#cbd5e1', color: '#0f172a', backgroundColor: '#ffffff' }}
        >
          <div className="mb-2 flex items-center justify-between border-b pb-2" style={{ borderColor: '#e2e8f0' }}>
            <span className="font-semibold">Claim &amp; Telemetry Receipt</span>
            <span className="text-[11px]" style={{ color: '#475569' }}>
              {telemetry.model}
            </span>
          </div>

          <div className="mb-2 grid grid-cols-2 gap-1 text-[11px]" style={{ color: '#334155' }}>
            <span>{`Latency: ${telemetry.latency_ms} ms`}</span>
            <span>{`Rewrites: ${telemetry.rewrites_used}`}</span>
            <span>{`Tokens: ${telemetry.input_tokens} in / ${telemetry.output_tokens} out`}</span>
            <span>{`Fallback: ${audit.fell_back_to_deterministic ? 'Yes' : 'No'}`}</span>
          </div>

          <ul className="max-h-48 space-y-1.5 overflow-y-auto text-[11px]">
            {audit.checks.map((c) => (
              <li
                key={c.claim_id}
                className="rounded border p-1.5"
                style={{
                  borderColor: c.passed ? '#bbf7d0' : '#fecaca',
                  backgroundColor: c.passed ? '#f0fdf4' : '#fef2f2',
                }}
              >
                <div className="flex justify-between font-medium">
                  <span>{c.metric_name}</span>
                  <span>{c.passed ? 'PASS' : 'CAUGHT'}</span>
                </div>
                <div>
                  {`claimed=${c.claimed_value}${c.unit ? ` ${c.unit}` : ''}`}
                  {c.expected_value != null ? ` / expected=${c.expected_value}` : ''}
                </div>
                {c.source_ids && c.source_ids.length > 0 && (
                  <div style={{ color: '#475569' }}>{`sources: ${c.source_ids.join(', ')}`}</div>
                )}
                {c.reason && <div style={{ color: '#991b1b' }}>{c.reason}</div>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export default TelemetryPill;
