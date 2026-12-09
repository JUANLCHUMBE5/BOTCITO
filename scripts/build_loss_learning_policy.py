"""Build a PAPER-only block policy from locally closed trades."""
from __future__ import annotations
import argparse, json, sqlite3
from collections import defaultdict, deque
from pathlib import Path

def main() -> None:
    p=argparse.ArgumentParser(); p.add_argument("--db",default="data/trading_bot.db"); p.add_argument("--output",default="data/audit/loss_learning_policy.json"); args=p.parse_args()
    db=sqlite3.connect(args.db); db.row_factory=sqlite3.Row
    rows=[dict(r) for r in db.execute("select * from trades order by created_at,id")]
    pending=defaultdict(deque); results=defaultdict(list)
    for row in rows:
        side=str(row["side"])
        if side in {"LONG","SHORT"}:
            try: setup=json.loads(row.get("context_json") or "{}").get("experiment_setup") or "unknown"
            except json.JSONDecodeError: setup="unknown"
            pending[(row["account_name"],row["symbol"],side)].append((setup,row))
        elif side.startswith("CLOSE_"):
            direction=side[6:]; key=(row["account_name"],row["symbol"],direction)
            if pending[key]:
                setup,_=pending[key].popleft(); results[(row["symbol"],setup,direction)].append(float(row.get("pnl") or 0))
    blocked={}; report={}
    for (symbol,setup,direction), pnls in results.items():
        n=len(pnls); wins=sum(v>0 for v in pnls); net=sum(pnls); gross_loss=abs(sum(v for v in pnls if v<0)); pf=sum(v for v in pnls if v>0)/gross_loss if gross_loss else None
        item={"operations":n,"win_rate":wins/n,"net_pnl_usd":round(net,4),"profit_factor":round(pf,4) if pf is not None else None}
        report[f"{symbol}|{setup}|{direction}"]=item
        if n>=5 and net<0 and wins/n<=.40 and (pf is None or pf<.80): blocked[f"{symbol}|{setup}|{direction}"]=item
    out={"version":1,"purpose":"PAPER-only historical loss guardrail; review before enabling","blocked":blocked,"all_patterns":report}
    path=Path(args.output); path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(out,indent=2),encoding="utf-8")
    print(json.dumps({"output":str(path),"blocked":len(blocked)},indent=2))
if __name__ == "__main__": main()
