//! ashyq-frost: 2-of-3 FROST authorization of a fund payout (docs/FROST.md).
//!
//! The Zcash Foundation's FROST crates with the RedPallas ciphersuite that Orchard spend
//! authorization uses (`reddsa::frost::redpallas`, re-randomized FROST):
//!
//!   keygen  --dir D [--n 3 --t 2]                     distributed key generation, one share file per treasurer
//!   sign    --dir D --signers 1,2 --message-file M --out A.json
//!                                                     round 1, round 2, aggregate; checks the result
//!   lone    --dir D --signer 1 --message-file M --out A.json
//!                                                     what ONE treasurer can sign alone (for the refusal tests)
//!   verify  --auth A.json --message-file M            checks A against the group key (exit 0 valid, 1 invalid)
//!   basepoint                                         the Orchard SpendAuth basepoint, hex (for the Python verifier)
//!
//! Keys live only in the directory given (a temporary one in the demo); nothing is sent anywhere.

use std::collections::{BTreeMap, HashMap};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use frost_rerandomized::frost_core::{frost, Ciphersuite, Field, Group};
use frost_rerandomized::RandomizedParams;
use rand_core::OsRng;
use reddsa::frost::redpallas::{self as fr, PallasBlake2b512 as P};
use reddsa::orchard::SpendAuth;
use serde_json::{json, Value};

type Scalar = <<<P as Ciphersuite>::Group as Group>::Field as Field>::Scalar;

const AUTH_FORMAT: &str = "ashyq-frost-auth/1";

fn arg(args: &[String], name: &str) -> Option<String> {
    args.iter().position(|a| a == name).and_then(|i| args.get(i + 1)).cloned()
}

fn need(args: &[String], name: &str) -> Result<String, String> {
    arg(args, name).ok_or_else(|| format!("missing {name}"))
}

fn id_of(n: u16) -> Result<fr::Identifier, String> {
    fr::Identifier::try_from(n).map_err(|e| format!("identifier {n}: {e:?}"))
}

fn id_num(id: &fr::Identifier) -> u16 {
    let b = id.serialize();
    u16::from_le_bytes([b[0], b[1]])
}

fn elem_hex(e: &<<P as Ciphersuite>::Group as Group>::Element) -> String {
    hex::encode(<<P as Ciphersuite>::Group as Group>::serialize(e))
}

fn scalar_hex(s: &Scalar) -> String {
    hex::encode(<<<P as Ciphersuite>::Group as Group>::Field as Field>::serialize(s))
}

fn write_json(path: &Path, v: &Value) -> Result<(), String> {
    fs::write(path, serde_json::to_string_pretty(v).unwrap() + "\n").map_err(|e| format!("{}: {e}", path.display()))
}

fn read_json(path: &Path) -> Result<Value, String> {
    let s = fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    serde_json::from_str(&s).map_err(|e| format!("{}: {e}", path.display()))
}

fn share_path(dir: &Path, i: u16) -> PathBuf {
    dir.join(format!("share-{i}.json"))
}

/// DKG (RFC 9591 / frost-core keys::dkg): every treasurer's secret polynomial stays in its own part;
/// only round-1 packages (commitments, proof of knowledge) and the round-2 package addressed to each
/// peer are exchanged. Here the three parties run in one process, each writes only its own share.
fn keygen(args: &[String]) -> Result<(), String> {
    let dir = PathBuf::from(need(args, "--dir")?);
    let n: u16 = arg(args, "--n").unwrap_or("3".into()).parse().map_err(|_| "--n")?;
    let t: u16 = arg(args, "--t").unwrap_or("2".into()).parse().map_err(|_| "--t")?;
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let ids: Vec<fr::Identifier> = (1..=n).map(id_of).collect::<Result<_, _>>()?;
    let mut r1_secret = HashMap::new();
    let mut r1_pub = HashMap::new();
    for id in &ids {
        let (s, p) = frost::keys::dkg::part1::<P, _>(*id, n, t, OsRng).map_err(|e| format!("dkg part1: {e:?}"))?;
        r1_secret.insert(*id, s);
        r1_pub.insert(*id, p);
    }
    let mut r2_secret = HashMap::new();
    let mut inbox: HashMap<fr::Identifier, HashMap<fr::Identifier, _>> = HashMap::new();
    for id in &ids {
        let others: HashMap<_, _> = r1_pub.iter().filter(|(k, _)| *k != id).map(|(k, v)| (*k, v.clone())).collect();
        let (s, out) = frost::keys::dkg::part2(r1_secret.remove(id).unwrap(), &others)
            .map_err(|e| format!("dkg part2: {e:?}"))?;
        r2_secret.insert(*id, s);
        for (to, pkg) in out {
            inbox.entry(to).or_default().insert(*id, pkg);
        }
    }
    let mut group: Option<fr::keys::PublicKeyPackage> = None;
    for id in &ids {
        let others: HashMap<_, _> = r1_pub.iter().filter(|(k, _)| *k != id).map(|(k, v)| (*k, v.clone())).collect();
        let (kp, pkp) = frost::keys::dkg::part3(&r2_secret[id], &others, &inbox[id])
            .map_err(|e| format!("dkg part3: {e:?}"))?;
        if let Some(g) = &group {
            if g != &pkp {
                return Err("dkg: treasurers disagree on the group key".into());
            }
        }
        group = Some(pkp);
        let n_id = id_num(id);
        write_json(&share_path(&dir, n_id), &json!({
            "format": "ashyq-frost-share/1",
            "identifier": n_id,
            "secret_share": hex::encode(kp.secret_share().serialize()),
            "verifying_share": hex::encode(kp.public().serialize()),
            "group_vk": hex::encode(kp.group_public().serialize()),
        }))?;
    }
    let g = group.unwrap();
    let shares: BTreeMap<String, String> = g.signer_pubkeys().iter()
        .map(|(k, v)| (id_num(k).to_string(), hex::encode(v.serialize()))).collect();
    let vk = hex::encode(g.group_public().serialize());
    write_json(&dir.join("group.json"), &json!({
        "format": "ashyq-frost-group/1",
        "ciphersuite": P::ID,
        "keygen": "dkg",
        "threshold": t,
        "n": n,
        "group_vk": vk,
        "verifying_shares": shares,
    }))?;
    println!("{}", json!({"group_vk": vk, "threshold": t, "n": n, "keygen": "dkg"}));
    Ok(())
}

fn load_group(dir: &Path) -> Result<(Value, fr::keys::PublicKeyPackage), String> {
    let v = read_json(&dir.join("group.json"))?;
    let vk = fr::VerifyingKey::deserialize(hex32(&v["group_vk"])?).map_err(|e| format!("group_vk: {e:?}"))?;
    let mut shares = HashMap::new();
    for (k, x) in v["verifying_shares"].as_object().ok_or("verifying_shares missing")? {
        let id = id_of(k.parse().map_err(|_| "bad share id")?)?;
        let vs = frost::keys::VerifyingShare::<P>::deserialize(hex32(x)?).map_err(|e| format!("share {k}: {e:?}"))?;
        shares.insert(id, vs);
    }
    Ok((v, fr::keys::PublicKeyPackage::new(shares, vk)))
}

fn load_share(dir: &Path, i: u16) -> Result<fr::keys::KeyPackage, String> {
    let v = read_json(&share_path(dir, i))?;
    let e = |x: String| format!("share-{i}.json: {x}");
    let secret = frost::keys::SigningShare::<P>::deserialize(hex32(&v["secret_share"]).map_err(e)?)
        .map_err(|x| e(format!("{x:?}")))?;
    let public = frost::keys::VerifyingShare::<P>::deserialize(hex32(&v["verifying_share"]).map_err(e)?)
        .map_err(|x| e(format!("{x:?}")))?;
    let group = fr::VerifyingKey::deserialize(hex32(&v["group_vk"]).map_err(e)?).map_err(|x| e(format!("{x:?}")))?;
    Ok(fr::keys::KeyPackage::new(id_of(i)?, secret, public, group))
}

fn hex32(v: &Value) -> Result<[u8; 32], String> {
    let s = v.as_str().ok_or("expected a hex string")?;
    hex::decode(s).map_err(|e| e.to_string())?.try_into().map_err(|_| "expected 32 bytes".to_string())
}

fn parse_signers(s: &str) -> Result<Vec<u16>, String> {
    let mut v: Vec<u16> = s.split(',').map(|x| x.trim().parse::<u16>().map_err(|_| format!("bad signer {x}")))
        .collect::<Result<_, _>>()?;
    v.sort();
    v.dedup();
    Ok(v)
}

fn auth_json(g: &Value, params: &RandomizedParams<P>, sig: [u8; 64], signers: &[u16], msg: &[u8], how: &str) -> Value {
    json!({
        "format": AUTH_FORMAT,
        "ciphersuite": P::ID,
        "rerandomized": true,
        "group_vk": g["group_vk"],
        "threshold": g["threshold"],
        "n": g["n"],
        "signers": signers,
        "randomizer": scalar_hex(params.randomizer()),
        "randomized_vk": hex::encode(params.randomized_group_public_key().serialize()),
        "signature": hex::encode(sig),
        "message_hex": hex::encode(msg),
        "signed_by": how,
    })
}

/// Round 1 (each signer commits to two nonces), the coordinator's signing package with a fresh
/// randomizer, round 2 (each signer's share), aggregation; frost-rerandomized checks the aggregate
/// against the randomized group key and names a cheating share if it fails.
fn sign(args: &[String]) -> Result<(), String> {
    let dir = PathBuf::from(need(args, "--dir")?);
    let signers = parse_signers(&need(args, "--signers")?)?;
    let msg = fs::read(need(args, "--message-file")?).map_err(|e| e.to_string())?;
    let out = PathBuf::from(need(args, "--out")?);
    let (g, pkp) = load_group(&dir)?;
    let t = g["threshold"].as_u64().unwrap_or(2) as usize;
    if signers.len() < t {
        return Err(format!("refused: {} signer(s), the group needs {t}", signers.len()));
    }
    let mut nonces = HashMap::new();
    let mut commitments = BTreeMap::new();
    let mut keys = HashMap::new();
    for &i in &signers {
        let kp = load_share(&dir, i)?;
        let (n, c) = fr::round1::commit(kp.secret_share(), &mut OsRng);
        nonces.insert(*kp.identifier(), n);
        commitments.insert(*kp.identifier(), c);
        keys.insert(*kp.identifier(), kp);
    }
    let package = fr::SigningPackage::new(commitments, &msg);
    let params = RandomizedParams::new(&pkp, OsRng);
    let mut shares = HashMap::new();
    for (id, kp) in &keys {
        let s = fr::round2::sign(&package, &nonces[id], kp, params.randomizer_point())
            .map_err(|e| format!("round2 signer {}: {e:?}", id_num(id)))?;
        shares.insert(*id, s);
    }
    let sig = fr::aggregate(&package, &shares, &pkp, &params).map_err(|e| format!("aggregate: {e:?}"))?;
    let sig_bytes: [u8; 64] = sig.serialize();
    // the same bytes as an ordinary Orchard spend-authorization signature (reddsa, no FROST code)
    let rk = reddsa::VerificationKey::<SpendAuth>::try_from(params.randomized_group_public_key().serialize())
        .map_err(|e| format!("rk: {e:?}"))?;
    rk.verify(&msg, &reddsa::Signature::<SpendAuth>::from(sig_bytes)).map_err(|e| format!("reddsa verify: {e:?}"))?;
    write_json(&out, &auth_json(&g, &params, sig_bytes, &signers, &msg, "frost"))?;
    println!("{}", json!({"ok": true, "signers": signers, "signature": hex::encode(sig_bytes)}));
    Ok(())
}

/// What one treasurer can produce alone: a RedPallas signature with only its own share as the key.
/// It is well formed and it is not valid under the group key; the verifier must refuse it.
fn lone(args: &[String]) -> Result<(), String> {
    let dir = PathBuf::from(need(args, "--dir")?);
    let i: u16 = need(args, "--signer")?.parse().map_err(|_| "--signer")?;
    let msg = fs::read(need(args, "--message-file")?).map_err(|e| e.to_string())?;
    let out = PathBuf::from(need(args, "--out")?);
    let (g, pkp) = load_group(&dir)?;
    let kp = load_share(&dir, i)?;
    let params = RandomizedParams::new(&pkp, OsRng);
    let sk = reddsa::SigningKey::<SpendAuth>::try_from(kp.secret_share().serialize())
        .map_err(|e| format!("share as key: {e:?}"))?;
    let alpha = <<<P as Ciphersuite>::Group as Group>::Field as Field>::serialize(params.randomizer());
    let alpha = <pasta_curves::pallas::Scalar as pasta_curves::group::ff::PrimeField>::from_repr(alpha).unwrap();
    let sig: [u8; 64] = sk.randomize(&alpha).sign(OsRng, &msg).into();
    write_json(&out, &auth_json(&g, &params, sig, &[i], &msg, "one-share"))?;
    println!("{}", json!({"ok": true, "signers": [i], "note": "one share only"}));
    Ok(())
}

fn verify(args: &[String]) -> Result<bool, String> {
    let a = read_json(Path::new(&need(args, "--auth")?))?;
    let msg = fs::read(need(args, "--message-file")?).map_err(|e| e.to_string())?;
    let h = |k: &str| -> Result<Vec<u8>, String> {
        hex::decode(a[k].as_str().ok_or(format!("{k} missing"))?).map_err(|e| format!("{k}: {e}"))
    };
    let vk: [u8; 32] = h("group_vk")?.try_into().map_err(|_| "group_vk length")?;
    let alpha: [u8; 32] = h("randomizer")?.try_into().map_err(|_| "randomizer length")?;
    let sig: [u8; 64] = h("signature")?.try_into().map_err(|_| "signature length")?;
    let vk = reddsa::VerificationKey::<SpendAuth>::try_from(vk).map_err(|e| format!("group_vk: {e:?}"))?;
    let alpha = Option::from(<pasta_curves::pallas::Scalar as pasta_curves::group::ff::PrimeField>::from_repr(alpha))
        .ok_or("randomizer is not a scalar")?;
    let rk = vk.randomize(&alpha);
    let ok = rk.verify(&msg, &reddsa::Signature::<SpendAuth>::from(sig)).is_ok();
    println!("{}", json!({"valid": ok, "randomized_vk": hex::encode(<[u8; 32]>::from(rk))}));
    Ok(ok)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let cmd = args.first().cloned().unwrap_or_default();
    let res = match cmd.as_str() {
        "keygen" => keygen(&args).map(|_| true),
        "sign" => sign(&args).map(|_| true),
        "lone" => lone(&args).map(|_| true),
        "verify" => verify(&args),
        "basepoint" => {
            println!("{}", elem_hex(&<<P as Ciphersuite>::Group as Group>::generator()));
            Ok(true)
        }
        _ => Err("usage: ashyq-frost keygen|sign|lone|verify|basepoint (see src/main.rs)".into()),
    };
    match res {
        Ok(true) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::from(1),
        Err(e) => {
            eprintln!("ashyq-frost: {e}");
            ExitCode::from(2)
        }
    }
}
