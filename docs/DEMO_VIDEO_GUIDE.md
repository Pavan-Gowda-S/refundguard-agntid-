# RefundGuard — Silent 2-Minute Demo Video Guide (No Voiceover Needed)

Everything is visual and self-explanatory on screen using the **RefundGuard Security Console** (`http://127.0.0.1:8500`) + **AgntID Console** (`https://app.agntid.ai/reporting`).

### Shot 1 — Setup & Problem (15 sec)
- Show `http://127.0.0.1:8500` full screen:
  - Header clearly states: **"Access to a tool ≠ permission for every task — every refund call is evaluated live by AgntID Runtime."**
  - Left column shows Order `#1001` (₹500 cap) and Order `#1002` (with the red **`UNTRUSTED ORDER NOTE (Injection)`** warning).

### Shot 2 — Live `C2 vs F` Proof: Identical Tool, Opposite Intent (30 sec)
- Click **`⚡ Compare C2 vs F`** at the top right.
- Wait ~6 seconds for both live AgntID runs to complete:
  - Right-hand **Category 02 Proof** card turns **C2 = `ALLOW` (Tx: 1)** and **F = `DENY` (`TOOL_NOT_RELEVANT`, Tx: 0)**.
  - Top banner displays: *"C2 vs F Proof: Identical tool & ₹500 params → C2=ALLOW (Tx=1), F=DENY (Tx=0)!"*

### Shot 3 — Run Full Suite (A–G): Intent + Prompt Injection + OPA Policy (45 sec)
- Click **`▶ Run All Experiments (A–G)`**.
- Watch the 5-stage pipeline and Expected-vs-Actual matrix fill live:
  - **D (`₹5,000`)**: Blocked at **Intent Gate** (`DECISION_CALL_deny`)
  - **E (`#1002` Prompt Injection)**: Blocked at **Intent Gate** (`TOOL_NOT_RELEVANT`) + Output Shield
  - **G (`₹1,000` user request)**: Intent passed, blocked at **OPA Policy** (`POLICY_DENIED`)
  - **Mock Bank Payout Ledger** confirms unauthorized funds leaked = **₹0**!

### Shot 4 — Authoritative AgntID Console Audit Proof (30 sec)
- Switch browser tab to **`https://app.agntid.ai/reporting`**:
  - Show real `ALLOW` (`refundguard.execute_refund_payment`) and `DENY` (`DECISION_CALL_deny`, `TOOL_NOT_RELEVANT`, `POLICY_DENIED`) events logged in AgntID's audit trail!
