# Submission form: text to paste

The form at buildz.cash/submit takes one project per team: one category and, on the same form, at most one challenge. The project is entered twice on that one form: in Category IV (Governance & Coordination) and in the Overpay challenge, with the same repository, commit and video. If the form asks for a separate challenge submission, paste the Overpay text below there.

| Field | Paste |
|---|---|
| Project name | Ashyq Qor (Ашық қор, the open fund) |
| One-line pitch | A charity fund on Zcash where the giver stays hidden and every coin's path is public: donors vote on spends, anyone recounts the books from one viewing key, and paid AI reports cover their own Overpay inference in ZEC. |
| Project category | Category IV: Governance & Coordination |
| Project challenge | Overpay Challenge: Open for Business (live Overpay calls made and recorded: docs/OVERPAY.md) |
| Project GitHub | https://github.com/waynescript1-ctrl/ashyq-qor |
| Exact Git commit | the full hash printed by the command below |
| Project demo | link to the video post in t.me/zcashkz/595 (VIDEO_POST_LINK); replay page https://ashyq-qor.pages.dev/ |
| Your name | Begzat Amangeldi (solo author; no teammates to add) |

**Description, Category IV** (the form shows no length limit):

> Small charities ask donors to trust them. Ashyq Qor is a donation fund on Zcash testnet: donors pay shielded from their own wallet with a memo carrying an anonymous donor code, vote on proposed spends weighted by what they gave, and every spend carries a receipt in its memo. Proposals carry a conflict-of-interest disclosure and milestones and are pinned on chain; a Compare page sets them side by side. The fund publishes one viewing key, so anyone recounts every donation, vote and spend; the server holds no spending key. Live run 2 on a fresh fund passed the audit 8/8 with the spend after the vote became final. The same rules run a student club vote and a participatory budget round (`python -m tools club`, demo data). Every privacy and security claim has a test; `python -m tools quickstart` runs it all from a fresh clone. Most of it was built before the event; docs/BUILD_LOG.md says what was built when.

**Description, Overpay challenge:**

> Ashyq Qor sells a campaign's audit in plain words for 0.001 ZEC. The buyer pays with a memo naming the report (page #/ai or `python -m tools paidreport`); the service sees the payment through its own watch-only wallet, waits for a confirmation, orders the rewording from Overpay's inference API, checks that every number, txid and verdict of the audit survives (else it delivers the template text) and publishes the report. Its books compare ZEC received with the cents Overpay charged and say whether the service is self-funding: at 0.28 to 0.56 cents per report it is above about $5.60 per ZEC. First mainnet sale on 19 Dec 2026: 0.001 ZEC, tx 5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a (block 3,693,463), report delivered 15 s later for 0.4466 cents of AI. Second mainnet sale on 20 Dec 2026: tx 1bbac18f95c936e0869995f0db4c66aac55b49c9471c527e8c60e5ee1ccf9620 (block 3,696,446), delivered as the checked template report with 0 cents of AI while Overpay answered upstream_unavailable. Three live testnet payments were delivered, the last by `python -m api` with PAID_REPORTS=1 on its own (txids in docs/OVERPAY.md). Honest limits: testnet TAZ has no market value, so self-funding is arithmetic; the Overpay reload from earned ZEC is automatic up to the mainnet signature, which a person gives (python -m tools autoreload; the loop ran end to end on testnet against a fake Overpay endpoint); a daily AI spend cap holds reports once reached.

**Final commit hash** (after the last push, on a clean `main`):

```bash
git fetch origin && git rev-parse origin/main        # paste this 40-character hash
git tag build-weekend-2026 origin/main && git push origin build-weekend-2026
python -m tools submitcheck                          # clean tree, pushed, README sections, timeline
```

**Team line:** one author. Commits signed "Wayne (laptop)" come from the same author's second computer; pull-request merges by the GitHub account waynescript2-ctrl are listed in the timeline.

## Checklist

- [ ] Repository is public and opens without signing in
- [ ] README.md at the root follows the template (sections 1 to 7, plus Demo, before/during, AI, licenses)
- [ ] Timeline is fresh: `python -m tools timeline --check`
- [ ] Tag `build-weekend-2026` points at the submitted commit
- [ ] Video of 3 minutes or less posted in t.me/zcashkz/595; its link pasted in the form and in README section 8
- [ ] No keys, seeds, tokens or personal contacts in the repository or the video
- [ ] Submitted before Sunday 20 Dec 2026 23:59 (UTC+5)
