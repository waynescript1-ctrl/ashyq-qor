# Who a fund like this fits

Real organisations and kinds of organisation in Kazakhstan that already collect money from many people and
report back on it. Each row is from the organisation's own site or an official government page, checked on
20 Dec 2026. **These are examples, not partners:** none of them has agreed to anything with us, and none
uses Ashyq Qor. No personal data is listed. The same list, in kk / ru / en, is on the Compare page
(`#/compare`, `web/compare.js`). What an adopter gets and pays: [ADOPTER_VALUE.md](ADOPTER_VALUE.md).

| Organisation | Kind | Why the format fits (from the source) | Preset | Source (checked 20 Dec 2026) |
|---|---|---|---|---|
| «Қазақстан халқына» social fund | public charity | publishes annual reports for 2022–2024 and a contracts registry | `simple` | https://qazaqstanhalqyna.kz/ |
| Kazakhstan Red Crescent Society | public charity | annual reports 2013–2025 and a donation portal | `simple` | https://redcrescent.kz/ru/otchety |
| Dara Charitable Foundation («Дара») | public charity | mentors for orphans, support for families of children with special needs; online donations | `simple` | https://dara.kz/ |
| Nazarbayev University student clubs | student clubs | more than 120 active clubs and a Student Fund Budget Committee | `club` | https://nu.edu.kz/students/student-organization-clubs/student-clubs/ |
| NU Impact Foundation, Student Club Projects 2026 | student projects | funds named club projects: a proposals-and-milestones shape | `grants` | https://fund.nu.edu.kz/en/programs/student-initiatives/student-club-projects-2026/ |
| School boards of trustees (Almaty) | school / parent fund | a school director reports yearly on money received and spent "перед попечительским советом и родительской общественностью" (Almaty education department, page of 10 Nov 2026) | `club` | https://www.gov.kz/org/almaty-edu/documents/details/1098437?lang=ru |
| House owners' associations (ОСИ) | house association | the monthly report to owners is due by the 20th of the next month and must be posted where everyone can see it (Almaty region akimat, 26 Aug 2025) | `club` | https://www.gov.kz/org/almobl/press/news/details/1056862?lang=ru |

What the fund adds for them: the books recount from one published viewing key, donors and members stay
private, and every payout names the decision it came from. What it does not do: it does not replace their
legal reporting, and nobody has run it on mainnet as a real fund yet ([MAINNET.md](MAINNET.md)).

## Objections we heard

Two funds we wrote to in December 2026 answered. Both answers are real; the funds are not named.

**"No."** Fair: nobody owes us a reason. Nothing here asks a fund to switch anything off. It keeps every way of
collecting it has now and can add one Zcash link next to them, or not at all.

**"We don't understand crypto."** A fund does not need to. The page `#/no-crypto` (kk / ru / en) says what each
side does:

- the fund publishes one link or QR code and reads its own page (what came in, what went out, the balance);
  reading needs no wallet; receiving and spending need one Zcash wallet app, set up once;
- the donor opens the link or scans the code in a Zcash wallet and confirms; the memo with the fund's code is
  filled in by the link, and the donor can check with a donor code that the donation was counted;
- ZEC becomes tenge through an exchange the fund chooses, outside this service, at that exchange's fee. We
  never hold the money: it goes from the donor's wallet to the fund's wallet. Tenge on the fund page is shown
  next to every ZEC amount, marked approximate, at the rate of a stated day (`docs/runs/zec-kzt.rate.json`,
  1 ZEC ≈ 313 296 ₸ on 20 Dec 2026, CoinGecko).

What we do not claim: that a fund can skip the exchange step, that the rate holds, or that this replaces the
fund's accounting and legal reports.

## Start a fund like this

On testnet first; the command writes a folder with the rules and a README, and asks for nothing when
`--name` is given:

```
python -m tools newfund --name "Robotics club" --preset club --network test --langs kk,ru,en
```

`--preset simple` for a charity without voting, `club` when members vote with their dues, `grants` for
proposals with review and milestones. Next steps: [ADOPT.md](ADOPT.md).
