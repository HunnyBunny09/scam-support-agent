"""A small fake SelamatPay for end-to-end tests: verification, transactions, payee risk, actions, tickets."""


class FakeWallet:
    def __init__(self, pending=450.0, payee_mule=True, completed_scam=None, ticket_status="pending", fail=None):
        self.calls, self.fail, self.ticket_status = [], fail or set(), ticket_status
        self.txns = [{"txn_id": "TXOLD1", "amount": 169.33, "status": "COMPLETED", "payee_id": "P1", "payee_name": "Pasar Mini",
                      "time": "2026-12-06T10:00"}]
        if pending:
            self.txns.insert(0, {"txn_id": "TXP1", "amount": pending, "status": "PENDING", "payee_id": "P9",
                                 "payee_name": "Ali Trading", "time": "2026-12-07T22:05"})
        if completed_scam:
            self.txns.insert(0, {"txn_id": "TXC1", "amount": completed_scam, "status": "COMPLETED", "payee_id": "P9",
                                 "payee_name": "Ali Trading", "time": "2026-12-07T21:30"})
        self.payee_mule, self.failures = payee_mule, 0

    def __call__(self, name, args):
        self.calls.append((name, args))
        if name in self.fail:
            return 503, {"error": "tool down"}
        if name == "start_verification":
            return 200, {"sent": True, "questions": ["last_amount", "email", "open_month", "last_payee"]}
        if name == "check_verification":
            good = args.get("otp") == "111111" and len(args.get("answers", {})) >= 2
            if not good:
                self.failures += 1
            return 200, {"verified": good, "attempts_left": max(0, 2 - self.failures)}
        if name == "get_transactions":
            return 200, {"transactions": self.txns}
        if name == "get_profile":
            return 200, {"profile": {"name": "L** M**", "opened": "2024-01-10"}, "balance": 1000, "wallet_status": "ACTIVE"}
        if name == "get_devices":
            return 200, {"registered_device": "D1", "current_session_device": "D1", "login_events": []}
        if name == "get_prior_cases":
            return 200, {"cases": []}
        if name == "get_open_alerts":
            return 200, {"alerts": []}
        if name == "get_payee_risk":
            return 200, {"payee_id": args["payee_id"], "account_age_days": 5,
                         "distinct_senders_72h": 9 if self.payee_mule else 1, "mule_indicator": self.payee_mule,
                         "your_previous_payments": 0}
        if name == "propose_action":
            return 200, {"proposal_id": f"PR{len(self.calls)}", "status": "pending"}
        if name == "get_ticket":
            return 200, {"status": self.ticket_status, "waiting_minutes": 6}
        if name == "escalate":
            return 200, {"ticket_id": "T1", "status": "open"}
        return 200, {"ok": True}

    def names(self):
        return [n for n, _ in self.calls]
