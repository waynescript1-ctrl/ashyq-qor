# Submission form: text to paste

The form at buildz.cash/submit takes one project per team: one category and, on the same form, at most one challenge. There is no second entry: the Overpay challenge is the "Project challenge" field of the same submission, with the same repository, commit and video.

| Field | Paste |
|---|---|
| Project name | Ashyq Qor (Ашық қор, the open fund) |
| One-line pitch | A charity fund on Zcash where the giver stays hidden and every coin's path is public: donors vote on spends, anyone recounts the books from one viewing key. |
| Project category | Governance & Coordination |
| Project challenge | Overpay Challenge: Open for Business, only if a live Overpay call is made and recorded before submitting; otherwise None selected (see below) |
| Project GitHub | https://github.com/waynescript1-ctrl/ashyq-qor |
| Exact Git commit | the full hash printed by the command below |
| Project demo | link to the video post in t.me/zcashkz/595 (VIDEO_POST_LINK) |
| Your name | Begzat Amangeldi (solo author; no teammates to add) |

**Description** (the form shows no length limit; 574 characters):

> Small charities ask donors to trust them. Ashyq Qor is a donation fund on Zcash testnet: donors pay shielded from their own wallet with a memo carrying an anonymous donor code, vote on proposed spends weighted by what they gave, and every spend carries a receipt in its memo. The fund publishes one viewing key, so anyone can recount every donation, vote and spend; the server holds no spending key. Live run 2 on a fresh fund passed the audit 8/8 with the spend after the vote became final. Most of it was built before the event; docs/BUILD_LOG.md says what was built when.

**Overpay line, if that challenge is chosen:** the plain-words audit can be reworded by a model through Overpay's inference API (`--backend overpay`), and the fund pays for that inference in ZEC only after donors approve a spend proposal (docs/AI_HELPER.md). Honest status: tested against a local stub only, not yet against the live service.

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
