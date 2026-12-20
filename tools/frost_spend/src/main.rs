//! ashyq-frost-spend: a Zcash testnet spend whose spend authorization signature is a 2-of-3
//! FROST RedPallas signature of the treasurers (docs/FROST.md, "On-chain spend").
//!
//!   keygen  --dir D [--n 3 --t 2]        DKG; writes group.json (public + viewing seed) and share-<i>.json
//!   init    --dir D                      creates the group wallet (viewing key only) at D/wallet.sqlite
//!   sync    --dir D                      syncs over lightwalletd, prints the balance
//!   send    --dir D --to ADDR --zat N --signers 1,3
//!                                        builds, proves, FROST-signs with the given shares, broadcasts;
//!                                        writes D/spend-<txid>.json (sighash, alpha, signature per spend)
//!   address --dir D                      the group's unified address
//!
//! Lightwalletd: --lwd URL, default https://testnet.zec.rocks:443. Testnet only.

mod cache;
mod group;
mod wallet;

use std::path::{Path, PathBuf};

use anyhow::{bail, Context, Result};
use orchard::keys::Scope;
use zcash_keys::address::UnifiedAddress;
use zcash_keys::keys::UnifiedFullViewingKey;

fn arg(args: &[String], name: &str) -> Option<String> {
    args.iter().position(|a| a == name).and_then(|i| args.get(i + 1)).cloned()
}

fn load_public(dir: &Path) -> Result<group::Public> {
    let s = std::fs::read_to_string(dir.join("group.json")).context("no group.json: run keygen first")?;
    Ok(serde_json::from_str(&s)?)
}

fn load_share(dir: &Path, i: u16) -> Result<group::Share> {
    let s = std::fs::read_to_string(dir.join(format!("share-{i}.json"))).with_context(|| format!("no share-{i}.json"))?;
    Ok(serde_json::from_str(&s)?)
}

fn ufvk_and_address(p: &group::Public) -> Result<(UnifiedFullViewingKey, String)> {
    let fvk = group::fvk(p)?;
    let ufvk = UnifiedFullViewingKey::from_orchard_fvk(fvk.clone()).map_err(|e| anyhow::anyhow!("{e:?}"))?;
    let ua = UnifiedAddress::from_receivers(Some(fvk.address_at(0u32, Scope::External)), None, None, None, None)
        .context("unified address")?;
    Ok((ufvk, ua.encode(&wallet::NETWORK)))
}

fn main() -> Result<()> {
    // Building and proving a PCZT needs more than the default 1 MiB main-thread stack on Windows.
    std::thread::Builder::new()
        .stack_size(256 << 20)
        .spawn(|| {
            tokio::runtime::Builder::new_multi_thread()
                .enable_all()
                .thread_stack_size(64 << 20)
                .build()?
                .block_on(run())
        })?
        .join()
        .map_err(|_| anyhow::anyhow!("worker thread panicked"))?
}

async fn run() -> Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let dir = PathBuf::from(arg(&args, "--dir").unwrap_or_else(|| "infra/secrets/frost_spend".into()));
    let lwd = arg(&args, "--lwd").unwrap_or_else(|| "https://testnet.zec.rocks:443".into());
    let db = dir.join("wallet.sqlite");
    match args.first().map(String::as_str) {
        Some("keygen") => {
            let n: u16 = arg(&args, "--n").map(|s| s.parse()).transpose()?.unwrap_or(3);
            let t: u16 = arg(&args, "--t").map(|s| s.parse()).transpose()?.unwrap_or(2);
            if dir.join("group.json").exists() {
                bail!("{} already has a group; remove it by hand for a new one", dir.display());
            }
            let (p, shares) = group::dkg(n, t, &mut rand::rngs::OsRng)?;
            std::fs::create_dir_all(&dir)?;
            std::fs::write(dir.join("group.json"), serde_json::to_string_pretty(&p)?)?;
            for (i, s) in shares.iter().enumerate() {
                std::fs::write(dir.join(format!("share-{}.json", i + 1)), serde_json::to_string_pretty(s)?)?;
            }
            let (ufvk, addr) = ufvk_and_address(&p)?;
            std::fs::write(dir.join("address.txt"), format!("{addr}\n"))?;
            std::fs::write(dir.join("ufvk.txt"), format!("{}\n", ufvk.encode(&wallet::NETWORK).map_err(|e| anyhow::anyhow!("{e:?}"))?))?;
            println!("{t}-of-{n} group ready\ngroup key (ak): {}\naddress: {addr}", hex::encode(group::group_ak(&p.public)?));
        }
        Some("address") => {
            let (_, addr) = ufvk_and_address(&load_public(&dir)?)?;
            println!("{addr}");
        }
        Some("init") => {
            let (ufvk, addr) = ufvk_and_address(&load_public(&dir)?)?;
            let mut c = wallet::connect(&lwd).await?;
            let b = wallet::init(&db, &mut c, &ufvk).await?;
            println!("wallet created, birthday {b}\naddress: {addr}");
        }
        Some("sync") => {
            let mut c = wallet::connect(&lwd).await?;
            wallet::sync(&db, &mut c).await?;
            let (spendable, total, scanned, tip) = wallet::balance(&db)?;
            println!("scanned {scanned}/{tip}; spendable {spendable} zat, total {total} zat");
        }
        Some("send") => {
            let p = load_public(&dir)?;
            let to = arg(&args, "--to").context("--to ADDR")?;
            let zat: u64 = arg(&args, "--zat").context("--zat N")?.parse()?;
            let ids: Vec<u16> = arg(&args, "--signers")
                .unwrap_or_else(|| "1,2".into())
                .split(',')
                .map(|x| x.trim().parse::<u16>())
                .collect::<Result<_, _>>()?;
            let shares: Vec<group::Share> = ids.iter().map(|&i| load_share(&dir, i)).collect::<Result<_>>()?;
            let refs: Vec<&group::Share> = shares.iter().collect();
            let mut c = wallet::connect(&lwd).await?;
            wallet::sync(&db, &mut c).await?;
            let r = wallet::send(&db, &mut c, &p, &refs, ids, &to, zat).await?;
            let out = dir.join(format!("spend-{}.json", r.txid));
            std::fs::write(&out, serde_json::to_string_pretty(&r)?)?;
            println!("{}", serde_json::to_string_pretty(&r)?);
        }
        Some("check") => {
            // Public check of a receipt against the mined transaction: no share, no viewing seed needed.
            let path = arg(&args, "--receipt").context("--receipt FILE")?;
            let r: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&path)?)?;
            let s = |k: &str| r[k].as_str().map(str::to_string).with_context(|| format!("receipt has no {k}"));
            let txid = s("txid")?;
            let ak: [u8; 32] = hex::decode(s("group_key_ak")?)?.as_slice().try_into()?;
            let raw = match arg(&args, "--raw") {
                Some(f) => hex::decode(std::fs::read_to_string(f)?.trim())?,
                None => {
                    let mut c = wallet::connect(&lwd).await?;
                    let mut h = hex::decode(&txid)?;
                    h.reverse();
                    let rt = c
                        .get_transaction(zcash_client_backend::proto::service::TxFilter { block: None, index: 0, hash: h })
                        .await?
                        .into_inner();
                    if rt.height == 0 { println!("in the mempool, not mined yet"); } else { println!("mined at height {}", rt.height); }
                    rt.data
                }
            };
            if let Some(out) = arg(&args, "--save-raw") {
                std::fs::write(out, hex::encode(&raw) + "\n")?;
            }
            let tx = zcash_primitives::transaction::Transaction::read(&raw[..], zcash_protocol::consensus::BranchId::Nu6)
                .context("transaction does not parse")?;
            if tx.txid().to_string() != txid {
                bail!("raw bytes hash to {}, not {txid}", tx.txid());
            }
            let vk = orchard::primitives::redpallas::VerificationKey::<orchard::primitives::redpallas::SpendAuth>::try_from(ak)
                .map_err(|_| anyhow::anyhow!("group key invalid"))?;
            let mut ok = 0;
            for sp in r["spends"].as_array().context("spends")? {
                let pool = sp["pool"].as_str().unwrap_or("");
                let bundle = if pool == "orchard" { tx.orchard_bundle() } else { tx.ironwood_bundle() }.context("no bundle")?;
                let i = sp["action"].as_u64().context("action")? as usize;
                let action = bundle.actions().get(i).context("no such action")?;
                let alpha: [u8; 32] = hex::decode(sp["alpha"].as_str().context("alpha")?)?.as_slice().try_into()?;
                let a = Option::<pasta_curves::pallas::Scalar>::from(ff::PrimeField::from_repr(alpha)).context("alpha")?;
                let rk_onchain: [u8; 32] = action.rk().into();
                let rk_group: [u8; 32] = (&vk.randomize(&a)).into();
                let sig_onchain: [u8; 64] = action.authorization().into();
                let sig_receipt = hex::decode(sp["signature"].as_str().context("signature")?)?;
                let sighash: [u8; 32] = hex::decode(sp["sighash"].as_str().context("sighash")?)?.as_slice().try_into()?;
                let verifies = action.rk().verify(&sighash, action.authorization()).is_ok();
                println!(
                    "{pool} action {i}: rk on chain {} = group key + [alpha]G: {}; signature on chain = FROST signature: {}; verifies under rk: {}",
                    hex::encode(rk_onchain),
                    rk_onchain == rk_group,
                    sig_onchain.as_slice() == sig_receipt.as_slice(),
                    verifies
                );
                if rk_onchain == rk_group && sig_onchain.as_slice() == sig_receipt.as_slice() && verifies {
                    ok += 1;
                }
            }
            let n = r["spends"].as_array().map(|v| v.len()).unwrap_or(0);
            println!("{} {ok}/{n} spends of {txid} authorized by the 2-of-3 group key", if ok == n && n > 0 { "PASS" } else { "FAIL" });
            if ok != n || n == 0 {
                std::process::exit(1);
            }
        }
        _ => bail!("commands: keygen | address | init | sync | send --to ADDR --zat N --signers 1,3 | check --receipt F [--raw F]"),
    }
    Ok(())
}
