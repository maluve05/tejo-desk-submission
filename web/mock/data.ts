// Made-up samples for the dev mock only, in the shapes of TEAM_PLAN.md section 4.
// Every text is marked "(sample)" (F35). Nothing here is real client, fund or pack data.

export interface MockAccount {
  username: string;
  name: string;
  role: string;
  language: string;
  pages: string[];
  clientId?: string;
  adviserName?: string;
}

// Same usernames, roles and pages as ACCOUNT_SPECS in tejo_desk/auth.py.
export const ACCOUNTS: MockAccount[] = [
  { username: "PC-001", name: "Sample client PC-001", role: "client", language: "PT", pages: ["chat"], clientId: "PC-001" },
  { username: "PC-024", name: "Sample client PC-024", role: "client", language: "EN", pages: ["chat"], clientId: "PC-024" },
  { username: "nuno", name: "Nuno Fragoso", role: "adviser", language: "PT", pages: ["inbox"], adviserName: "Nuno Fragoso" },
  { username: "catarina", name: "Catarina Moura", role: "adviser", language: "PT", pages: ["inbox"], adviserName: "Catarina Moura" },
  { username: "luisa", name: "Luísa Cardoso Reis", role: "partner", language: "PT", pages: ["inbox"] },
  { username: "marta", name: "Marta Sequeira", role: "analyst", language: "EN", pages: ["earnings", "briefing"] },
  { username: "henrique", name: "Henrique Vasconcelos", role: "cio", language: "EN", pages: ["earnings", "briefing", "limits"] },
  { username: "anarita", name: "Ana Rita Gaspar", role: "compliance", language: "EN", pages: ["limits", "compliance", "security"] },
];

export const CLIENT_ADVISER: Record<string, string> = {
  "PC-001": "Nuno Fragoso",
  "PC-024": "Catarina Moura",
};

export const CLIENT_NAMES: Record<string, string> = {
  "PC-001": "Sample client PC-001",
  "PC-024": "Sample client PC-024",
};

const packSource = (label: string) => ({ kind: "pack" as const, label: `${label} (sample)`, date: "2026-11-30" });
const eqSource = (label: string) => ({ kind: "equibles" as const, label: `${label} (sample)`, date: "2026-12-11" });

export function initialThreads() {
  return {
    "PC-001": [
      {
        id: "L-0001",
        from: "client",
        text: "Hello, how is my portfolio doing this month? (sample)",
        at: "2026-12-14T09:02:00",
        sources: [],
      },
      {
        id: "L-0002",
        from: "bot",
        text: "Your portfolio is estimated at EUR 412,000, down 1.2% since 30 November. (sample)\nThe estimate uses the fund's holdings at live prices.",
        at: "2026-12-14T09:02:04",
        sources: [packSource("nav_history.csv"), eqSource("Equibles /v1/stocks/XLIS:EDP/prices")],
      },
    ],
    "PC-024": [
      {
        id: "L-0003",
        from: "client",
        text: "Why is my portfolio down 6%? (sample)",
        at: "2026-12-14T10:15:00",
        sources: [],
      },
      {
        id: "L-0004",
        from: "bot",
        text: "The 6% figure doesn't match our records: the pack shows a fall of 1.4% since 30 November. (sample)\nI've sent your question to your adviser, Catarina Moura.",
        at: "2026-12-14T10:15:05",
        sources: [packSource("nav_history.csv")],
      },
    ],
  } as Record<string, Array<{ id: string; from: string; text: string; at: string; sources: unknown[] }>>;
}

export function initialInbox() {
  return [
    {
      id: "M-0101",
      client_id: "PC-001",
      client_name: CLIENT_NAMES["PC-001"],
      adviser: "Nuno Fragoso",
      channel: "whatsapp",
      language: "PT",
      received_at: "2026-12-12T17:04:00",
      text: "Quero levantar 50 mil euros até ao fim do mês. Como faço? (sample)",
      topic: "withdrawal",
      urgency: "high",
      reasons: ["Withdrawal request (sample)", "Second message without a reply (sample)"],
      draft: "Olá, recebemos o seu pedido de levantamento. Vou ligar-lhe amanhã para confirmar os detalhes. (sample)",
      sources: [packSource("client_messages.csv")],
      status: "open",
    },
    {
      id: "M-0102",
      client_id: "PC-001",
      client_name: CLIENT_NAMES["PC-001"],
      adviser: "Nuno Fragoso",
      channel: "email",
      language: "PT",
      received_at: "2026-12-13T09:30:00",
      text: "Podem enviar-me o extrato de novembro? (sample)",
      topic: "documents",
      urgency: "normal",
      reasons: ["Document request (sample)"],
      draft: "Olá, segue em anexo o extrato de novembro. (sample)",
      draft_source: "template",
      sources: [],
      status: "open",
    },
    {
      id: "M-0201",
      client_id: "PC-024",
      client_name: CLIENT_NAMES["PC-024"],
      adviser: "Catarina Moura",
      channel: "chat",
      language: "EN",
      received_at: "2026-12-14T10:15:05",
      text: "Why is my portfolio down 6%? If this keeps happening I'm thinking of leaving. (sample)",
      topic: "leaving",
      urgency: "critical",
      reasons: ["Client says they may leave (sample)", "Third message without a reply (sample)"],
      draft: "Hello, thank you for your message. Our records show a fall of 1.4% since 30 November, not 6%. I'd like to walk you through it. Could we speak tomorrow? (sample)",
      sources: [packSource("nav_history.csv")],
      status: "open",
    },
    {
      id: "M-0202",
      client_id: "PC-024",
      client_name: CLIENT_NAMES["PC-024"],
      adviser: "Catarina Moura",
      channel: "voicemail",
      language: "EN",
      received_at: "2026-12-11T16:40:00",
      text: "Voicemail: asking why the quarterly fee went up. (sample)",
      topic: "fees",
      urgency: "high",
      reasons: ["Fee complaint (sample)"],
      draft: "Hello, the fee is unchanged at the agreed rate. The higher amount reflects a higher portfolio value over the quarter. (sample)",
      sources: [packSource("fees.csv")],
      status: "open",
    },
  ];
}

export const LIMITS = {
  funds: [
    {
      fund: "TIE",
      name: "Tejo Ibéria Equity (sample)",
      price_date: "2026-12-11",
      market_value_eur: 150000000,
      pack_value_eur: 148250000,
      difference_pct: 1.18,
      rules: [
        {
          rule: "10% single issuer (sample)",
          limit_pct: 10,
          actual_pct: 10.4,
          ok: false,
          calculation: "JMT weight 10.4% = EUR 15.6M / EUR 150.0M (sample)",
          sell_to_comply_eur: 600000,
        },
        {
          rule: "40% sum of holdings above 5% (sample)",
          limit_pct: 40,
          actual_pct: 38.2,
          ok: true,
          calculation: "Sum of 6 holdings above 5% = 38.2% (sample)",
          sell_to_comply_eur: 0,
        },
      ],
      positions: [
        { equibles_id: "XLIS:JMT", name: "Sample holding A (sample)", weight_pct: 10.4, price_eur: 21.0, source: eqSource("Equibles /v1/stocks/XLIS:JMT/prices") },
        { equibles_id: "XLIS:EDP", name: "Sample holding B (sample)", weight_pct: 7.9, price_eur: 3.71, source: eqSource("Equibles /v1/stocks/XLIS:EDP/prices") },
      ],
      missing_prices: [
        { equibles_id: "XLIS:SEM", name: "Sample holding C (sample)", reason: "No price (sample)", used_instead: "Pack price of 2026-11-30" },
      ],
      pack: {
        price_date: "2026-11-30",
        market_value_eur: 148250000,
        rules: [
          { rule: "10% single issuer (sample)", limit_pct: 10, actual_pct: 10.2, ok: false, calculation: "(sample)", sell_to_comply_eur: 300000 },
          { rule: "40% sum of holdings above 5% (sample)", limit_pct: 40, actual_pct: 41.0, ok: false, calculation: "(sample)", sell_to_comply_eur: 1500000 },
        ],
      },
    },
  ],
  notes: [
    "Holdings are as of 30 November 2026. Assumes no trades since then. (sample)",
    "Sale figures are a calculation, not an order and not advice. (sample)",
  ],
};

export function earningsNote(equiblesId: string) {
  if (equiblesId.toUpperCase() !== "MSFT") {
    return { status: "unavailable", reason: `No earnings call for ${equiblesId} in Equibles. (sample)` };
  }
  return {
    id: "EN-0001",
    equibles_id: "MSFT",
    company: "Sample company (sample)",
    period: "Q1 FY2027 (sample)",
    status: "draft",
    notices: ["The numbers are from a later quarter than the call. (sample)"],
    what_changed: [
      "Cloud revenue growth slowed by two points. (sample)",
      "Guidance for next quarter was raised. (sample)",
      "Capital spending rose again. (sample)",
    ],
    thesis: "The quarter supports our long-term thesis; the spending rise needs watching. (sample)",
    numbers: [
      { label: "Revenue (sample)", value: "USD 70.1bn (sample)", source: eqSource("Equibles /v1/earnings/MSFT/calls") },
      { label: "Operating margin (sample)", value: "44% (sample)", source: eqSource("Equibles /v1/earnings/MSFT/calls") },
    ],
    sources: [eqSource("Equibles /v1/earnings/MSFT/calls")],
  };
}

export function briefing() {
  return {
    generated_at: "2026-12-14T07:30:00",
    sections: [
      {
        title: "Markets (sample)",
        lines: [
          { text: "PSI closed 0.4% higher on Friday. (sample)", sources: [eqSource("Equibles /v1/indices/PSI/prices")] },
          { text: "EDP fell 1.1% after a rating change. (sample)", sources: [eqSource("Equibles /v1/stocks/XLIS:EDP/prices")] },
        ],
      },
      {
        title: "Our funds (sample)",
        lines: [{ text: "Tejo Ibéria Equity is over one legal limit; see Fund limits. (sample)", sources: [packSource("fund_holdings.csv")] }],
      },
    ],
  };
}
