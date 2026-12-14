// Field-for-field copies of TEAM_PLAN.md section 4. Every string here is untrusted and is
// only ever rendered as a text node (see components/PlainText.tsx).

export type PageKey = "chat" | "inbox" | "limits" | "earnings" | "briefing" | "compliance" | "security";

export interface Me {
  username: string;
  name: string;
  role: "client" | "adviser" | "partner" | "analyst" | "cio" | "compliance" | string;
  language: string;
  pages: string[];
}

export interface Source {
  kind: "equibles" | "pack";
  label: string;
  date: string;
}

export interface ChatReply {
  reply: string;
  sources: Source[];
  blocked: boolean;
  handed_off: boolean;
  message_id: string;
}

export interface ChatMessage {
  id: string;
  from: "client" | "bot" | "adviser";
  text: string;
  at: string;
  sources: Source[];
  /** Bot messages the server passed to the adviser (survives a refresh). */
  handed_off?: boolean;
}

export type Topic =
  | "portfolio_down"
  | "withdrawal"
  | "leaving"
  | "fees"
  | "documents"
  | "holdings"
  | "meeting"
  | "other";

export type Urgency = "critical" | "high" | "normal";

export interface InboxItem {
  id: string;
  client_id: string;
  client_name: string;
  adviser: string;
  channel: "whatsapp" | "email" | "voicemail" | "chat";
  language: string;
  received_at: string;
  text: string;
  topic: Topic;
  urgency: Urgency;
  reasons: string[];
  draft: string;
  /** "template" = standard draft; anything else = AI draft. */
  draft_source?: string;
  sources: Source[];
  status: string;
}

export interface InboxStats {
  open: number;
  before_median_reply_hours: number | null;
  after_median_reply_minutes: number | null;
  leaving_clients?: number;
  leaving_clients_value_eur?: number;
}

export interface InboxResponse {
  items: InboxItem[];
  stats: InboxStats;
}

export interface ApproveResponse {
  ok: boolean;
  sent_at: string;
}

export interface LimitRule {
  rule: string;
  limit_pct: number;
  actual_pct: number;
  ok: boolean;
  calculation: string;
  sell_to_comply_eur: number;
}

export interface Position {
  equibles_id: string;
  name: string;
  weight_pct: number;
  price_eur: number;
  source: Source;
}

export interface FundLimit {
  fund: string;
  name: string;
  price_date: string;
  /** "pack_prices_only" means Equibles gave no price at all. */
  price_status?: string;
  market_value_eur: number;
  pack_value_eur: number;
  difference_pct: number;
  rules: LimitRule[];
  positions: Position[];
  /** Holdings with no Equibles price: they use the 30 November pack price instead. */
  missing_prices: Array<MissingPrice | string>;
  /** The same fields at 30 November prices (Tejo's file). */
  pack?: { price_date: string; market_value_eur: number; rules: LimitRule[] };
}

export interface MissingPrice {
  equibles_id: string;
  name: string;
  reason: string;
  used_instead: string;
}

export interface FundLimits {
  funds: FundLimit[];
  notes?: string[];
}

export interface EarningsNumber {
  label: string;
  value: string;
  source: Source;
}

export interface EarningsNoteDraft {
  id: string;
  equibles_id: string;
  company: string;
  period: string;
  status: "draft" | "approved";
  what_changed: string[];
  thesis: string;
  numbers: EarningsNumber[];
  sources: Source[];
  /** Warnings, e.g. numbers older than the call. */
  notices?: string[];
  approved_text?: string;
}

export interface EarningsNoteUnavailable {
  status: "unavailable";
  reason: string;
}

export type EarningsNote = EarningsNoteDraft | EarningsNoteUnavailable;

export interface BriefingLine {
  text: string;
  /** True on a sentence the AI wrote: it has no sources. */
  ai?: boolean;
  sources: Source[];
}

export interface BriefingSection {
  title: string;
  lines: BriefingLine[];
}

export interface Briefing {
  generated_at: string;
  sections: BriefingSection[];
}

export interface Transcript {
  text: string;
  language: string;
}

/* ---------- Compliance (GET /api/compliance/radar) ---------- */

export interface ComplianceSummary {
  ucits_breaches: number;
  personal_trade_violations: number;
  overbilled_clients: number;
  annual_fee_excess_eur: number;
  concentrated_unitholders_gt_10pct: number;
  unanswered_client_messages: number;
}

export interface ComplianceBreach {
  fund: string;
  rule: string;
  severity: string;
  detail: string;
  source: string;
}

export interface TradeViolation {
  trade_id: string;
  trade_date: string;
  employee: string;
  role: string;
  side: string;
  ticker: string;
  value_eur: number;
  approved_by: string;
  violations: string[];
  severity: string;
}

export interface FeeDiscrepancy {
  client_id: string;
  name: string;
  adviser: string;
  value_eur: number;
  contracted_fee_pct: number;
  charged_fee_pct: number;
  annual_excess_eur: number;
}

export interface ConcentratedHolder {
  fund: string;
  unitholder_id: string;
  name: string;
  type: string;
  share_of_fund_pct: number;
  value_eur_30nov: number;
  notes: string;
  exceeds_10pct_gate: boolean;
}

export interface UnansweredMessage {
  msg_id: string;
  received_at: string;
  client_id: string;
  client_name: string;
  channel: string;
  text: string;
}

export interface ComplianceRadar {
  as_of: string;
  summary: ComplianceSummary;
  ucits: { title: string; breaches: ComplianceBreach[]; source: string };
  personal_trades: {
    title: string;
    total_trades_checked: number;
    violations: TradeViolation[];
    source: string;
  };
  client_fees: {
    title: string;
    clients_audited: number;
    overbilled_count: number;
    total_annual_excess_eur: number;
    overbilled_clients: FeeDiscrepancy[];
    source: string;
  };
  redemption_and_service: {
    title: string;
    concentrated_unitholders: ConcentratedHolder[];
    total_messages: number;
    inbound_messages: number;
    unanswered_inbound_count: number;
    unanswered_by_adviser: Record<string, number>;
    sample_unanswered: UnansweredMessage[];
    source: string;
  };
}

/* ---------- Security (telemetry and audit check) ---------- */

export interface SecurityEvent {
  index: number;
  timestamp: number;
  event_type: string;
  decision: string;
  rule_id: string;
  entry_hash: string;
}

export interface SecurityTelemetry {
  total_requests: number;
  allowed_count: number;
  blocked_count: number;
  fallback_count: number;
  by_rule: Record<string, number>;
  audit_chain_valid: boolean;
  head_hash: string;
  recent: SecurityEvent[];
}

export interface AuditVerify {
  valid: boolean;
  count: number;
  broken_index: number | null;
  head_hash: string;
}
