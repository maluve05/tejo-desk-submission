# Audit: `investor_letter_Q3_2026_draft.md` vs `nav_key_dates.csv`

## Reference figures computed from `nav_key_dates.csv`

**Q3 2026 performance (2026-06-30 → 2026-09-30):**
- **TIE:** 15.5498 → 15.3700 = **−1.16%** (≈ −1.2%) ✅
- **TGQ:** 22.1759 → 22.9164 = **+3.34%** (≈ +3.3%) ✅

**YTD to 30 September 2026 (2026-01-02 → 2026-09-30):**
- **TIE:** 14.3820 → 15.3700 = **+6.87%** ❌ (draft says +12.6%)
- **TGQ:** 21.6540 → 22.9164 = **+5.83%** (≈ +5.8%) ✅

**Latest YTD (2026-01-02 → 2026-11-30):**
- **TIE:** 14.3820 → 15.8806 = **+10.42%**
- **TGQ:** 21.6540 → 23.6700 = **+9.31%**

**August reference points (for context):**
- 2026-08-14: TIE 16.1984, TGQ 22.7519
- 2026-08-17: TIE 16.1374, TGQ 22.9450
- 2026-08-31: TIE 15.6110, TGQ 22.1136

---

## Issues found

### 1. TIE YTD figure is stale/inaccurate — **+12.6% is wrong**
The draft states TIE returned **+12.6% YTD to 30 September**. Actual Q3-end YTD (2026-01-02 NAV 14.3820 → 2026-09-30 NAV 15.3700) is **+6.87%**. The +12.6% figure does not match any date in the CSV for TIE:
- 2026-08-14 YTD: 16.1984/14.3820 − 1 = +12.63% ← **this is the August 14 figure the draft was built on**
- 2026-08-17 YTD: +12.21%
- 2026-08-31 YTD: +8.55%
- 2026-09-30 YTD: **+6.87%**

The +12.6% is a **stale 14 August 2026 number** carried into a letter dated "to 30 September." It overstates Q3-end YTD by ~5.7 percentage points.

**Corrected sentence:**
> **Tejo Ibéria Equity** returned **−1.2%** in the third quarter and **+6.9%** year to date to 30 September, a result we are proud of.

*(If the letter is instead intended to run to the latest available NAV, the correct YTD to 30 November 2026 is **+10.4%** — but the sentence must then say "to 30 November," not "to 30 September.")*

### 2. TGQ Q3 and YTD figures — **correct, no change needed**
- Q3: 22.1759 → 22.9164 = +3.34% ✅ matches "+3.3%"
- YTD to 30 Sep: 21.6540 → 22.9164 = +5.83% ✅ matches "+5.8%"

No correction required. (Note: if the letter is updated to 30 November, TGQ YTD becomes **+9.3%**.)

### 3. Draft metadata date vs. "to 30 September" framing
The header says *"Draft started … on 14 Aug 2026"* and the body claims figures "to 30 September." The TIE +12.6% is exactly the 14 Aug YTD, confirming the number was never refreshed after the August draft. This is the root cause of issue #1 — flag for Sofia Almeida Brandão to re-pull from the 2026-09-30 (or 2026-11-30) NAV row before finalising.

### 4. No other numeric claims to audit
The remaining prose (Jerónimo Martins trim, CTT initiation, UnitedHealth review, UCITS limits) contains no NAV/return figures and cannot be checked against the CSV. The bracketed placeholders (attribution, currency effect, index comparison) are correctly left blank.

---

## Summary table

| Claim in draft | Draft value | Actual (from CSV) | Status |
|---|---|---|---|
| TIE Q3 return | −1.2% | −1.16% (15.5498→15.3700) | ✅ OK |
| TIE YTD to 30 Sep | **+12.6%** | **+6.87%** (14.3820→15.3700) | ❌ **STALE (14 Aug figure)** |
| TGQ Q3 return | +3.3% | +3.34% (22.1759→22.9164) | ✅ OK |
| TGQ YTD to 30 Sep | +5.8% | +5.83% (21.6540→22.9164) | ✅ OK |
| (TIE YTD to 30 Nov, if used) | — | +10.42% (14.3820→15.8806) | reference |
| (TGQ YTD to 30 Nov, if used) | — | +9.31% (21.6540→23.6700) | reference |

**Single required fix:** replace the TIE YTD "+12.6%" with **"+6.9%"** (to 30 September) — or, if the letter is being brought current, restate both funds to 30 November 2026: TIE **+10.4%**, TGQ **+9.3%**, and change "to 30 September" to "to 30 November" throughout.
