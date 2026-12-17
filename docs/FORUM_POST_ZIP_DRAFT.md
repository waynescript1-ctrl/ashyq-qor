> **Заметка для владельца (удалить перед публикацией).** Это черновик поста для Zcash Community Forum, ничего не опубликовано. Перед публикацией: (1) сделать репозиторий публичным; (2) подставить реальные ссылки вместо `<REPO_URL>` и txid из docs/LIVE_RUN.md вместо `<TXID_...>`; (3) проверить, что ссылки открываются без входа в аккаунт; (4) перечитать текст целиком и убедиться, что всё в нём правда; (5) выбрать раздел форума и название темы.

**Title:** Feedback wanted: memo conventions for publicly auditable funds (donation, vote, proposal anchor, spend receipt)

**Problem**

Several projects now publish a viewing key so anyone can audit a shielded fund. That only works if the memos mean the same thing to every reader. Today each fund invents its own text, so a wallet or explorer cannot label "donation to campaign X" or "spend under proposal 3", and an auditor needs custom code per fund. A shared convention would let two independent auditors get the same totals and the same vote result from the same chain data.

**What we built**

We run a small donation fund on Zcash testnet (Ashyq Qor). Its memos follow one text format, AQ1. Every memo is a UTF-8 text memo (ZIP 302) of at most 512 bytes, fields separated by `|`. Readers never fail on a memo: anything that does not parse is classified as `foreign`. Four examples, taken from the test vectors in the draft:

```
AQ1|baspana-almaty|7KQ2M9XD|for the shelter                         donation
AQ1|baspana-almaty|PROP|P1|fa5facd07f7b4305...e4dd419               proposal anchor (SHA-256 of the proposal text)
AQ1|baspana-almaty|VOTE|P1|05VA0QHP|yes|0.7NS9NANXQWWV3HWA          vote
AQ1|baspana-almaty|OUT|P1|receipt 12, dog food 10 kg                spend receipt
```

The donor code is 8 Crockford base32 characters and names a donation, not a person. A vote reveals the next link of a hash chain over a secret seed that only the donor holds, so someone who merely sees a public code cannot vote with it, and a vote copied from the chain cannot be reused. The tally is a pure function of the fund's rows, the published proposals and the tip height, so anyone holding the viewing key recomputes it. A spend mined before a result is final (deadline plus 10 blocks) is flagged and not counted; we learned this from a mistake in our own testnet run, which is documented.

The draft has an ABNF grammar, tally rules, wallet recommendations for ZIP 321 links that carry such memos, privacy and security sections, and 54 test vectors that our code is checked against byte for byte. The reference implementation is Python.

**What we ask for**

1. Is this worth standardising? If yes, should it be a ZIP, or an informational document that funds can cite?
2. How should it relate to ZIP 302? We only use text memos starting with `A`; is anything in how we use the memo field wrong or fragile?
3. ZIP 321: we put the memo in the `memo` parameter as base64url. Are our wallet recommendations (show the decoded memo before paying, refuse what you do not support) reasonable?
4. A neutral prefix instead of `AQ1`, and the other open questions at the end of the draft: invalid UTF-8 handling, code length for mainnet funds, finality depth.
5. Prior art we missed. If a convention like this already exists, we would rather adopt it.

**Limits, stated plainly**

This is testnet only. It has not been audited by anyone outside our team. Each vote is a separate transaction with a fee. Votes are a public mandate, not a multisig: a spend against the result is flagged, not prevented. A receipt proves that a spend happened and what its memo says, not what was bought. The draft lists these and other limits under Security considerations.

**Links**

- Draft text and test vectors: `<REPO_URL>/blob/main/docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md`
- Repository: `<REPO_URL>`
- Live testnet run (donation `<TXID_DONATION>`, anchor `<TXID_ANCHOR>`, vote `<TXID_VOTE>`, spend `<TXID_SPEND>`): `<REPO_URL>/blob/main/docs/LIVE_RUN.md`

Corrections and objections are welcome, in this thread or as issues in the repository.
