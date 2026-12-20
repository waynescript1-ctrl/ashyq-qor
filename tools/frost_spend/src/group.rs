//! The treasurers' FROST group: DKG, the group's Orchard full viewing key, and the
//! re-randomized 2-of-3 signature of one spend.
//!
//! The group verifying key IS the Orchard spend validating key `ak`. Nobody ever holds the
//! matching `ask`: it exists only as three DKG shares, any two of which sign. The viewing
//! parts of the key (`nk`, `rivk`) come from a viewing seed all three treasurers keep; the
//! seed lets them see the fund's notes but cannot authorize a spend (a spend needs a
//! RedPallas signature under `rk = ak + [alpha]G`, i.e. under the group key).

use std::collections::BTreeMap;

use anyhow::{bail, Context, Result};
use orchard::keys::{FullViewingKey, SpendingKey};
use orchard::primitives::redpallas::{self, SpendAuth};
use rand::{CryptoRng, RngCore};
use reddsa::frost::redpallas as fr;
use reddsa::frost::redpallas::keys::EvenY;
use reddsa::frost::redpallas::rerandomized::{RandomizedParams, Randomizer};
use serde::{Deserialize, Serialize};

/// One treasurer's share. Secret.
#[derive(Serialize, Deserialize, Clone)]
pub struct Share {
    pub key_package: fr::keys::KeyPackage,
}

/// What every treasurer (and the coordinator) knows. `viewing_seed` gives view access only.
#[derive(Serialize, Deserialize, Clone)]
pub struct Public {
    pub n: u16,
    pub t: u16,
    pub public: fr::keys::PublicKeyPackage,
    pub viewing_seed: [u8; 32],
}

/// The group key as Orchard `ak` (32 bytes, even y as Orchard requires).
pub fn group_ak(public: &fr::keys::PublicKeyPackage) -> Result<[u8; 32]> {
    let bytes = public.verifying_key().serialize()?;
    let ak: [u8; 32] = bytes.as_slice().try_into().context("ak is not 32 bytes")?;
    if ak[31] & 0x80 != 0 {
        bail!("group key has odd y");
    }
    Ok(ak)
}

/// Orchard FVK = (ak from FROST, nk and rivk from the viewing seed).
pub fn fvk(p: &Public) -> Result<FullViewingKey> {
    let seed_key = Option::<SpendingKey>::from(SpendingKey::from_bytes(p.viewing_seed)).context("viewing seed invalid")?;
    let mut bytes = FullViewingKey::from(&seed_key).to_bytes();
    bytes[..32].copy_from_slice(&group_ak(&p.public)?);
    FullViewingKey::from_bytes(&bytes).context("group FVK invalid")
}

/// Distributed key generation, all participants in one process (each round's packages are
/// kept per sender/receiver exactly as they would travel between treasurers).
pub fn dkg<R: RngCore + CryptoRng>(n: u16, t: u16, rng: &mut R) -> Result<(Public, Vec<Share>)> {
    let ids: Vec<fr::Identifier> = (1..=n).map(fr::Identifier::try_from).collect::<Result<_, _>>()?;
    let mut r1_secret = BTreeMap::new();
    let mut r1_public = BTreeMap::new();
    for id in &ids {
        let (s, p) = fr::keys::dkg::part1(*id, n, t, &mut *rng)?;
        r1_secret.insert(*id, s);
        r1_public.insert(*id, p);
    }
    let mut r2_secret = BTreeMap::new();
    let mut inbox: BTreeMap<fr::Identifier, BTreeMap<fr::Identifier, _>> = BTreeMap::new();
    for id in &ids {
        let others: BTreeMap<_, _> = r1_public.iter().filter(|(k, _)| *k != id).map(|(k, v)| (*k, v.clone())).collect();
        let (s2, packages) = fr::keys::dkg::part2(r1_secret.remove(id).context("round 1 secret")?, &others)?;
        r2_secret.insert(*id, s2);
        for (to, pkg) in packages {
            inbox.entry(to).or_default().insert(*id, pkg);
        }
    }
    let mut shares = Vec::new();
    let mut group: Option<fr::keys::PublicKeyPackage> = None;
    for id in &ids {
        let others: BTreeMap<_, _> = r1_public.iter().filter(|(k, _)| *k != id).map(|(k, v)| (*k, v.clone())).collect();
        let (kp, public) = fr::keys::dkg::part3(&r2_secret[id], &others, inbox.get(id).context("round 2 inbox")?)?;
        // Orchard needs ak with even y: every participant negates key and share the same way.
        let even = public.has_even_y();
        let (kp, public) = (kp.into_even_y(Some(even)), public.into_even_y(Some(even)));
        match &group {
            None => group = Some(public),
            Some(g) if g.verifying_key() != public.verifying_key() => bail!("participants disagree on the group key"),
            _ => {}
        }
        shares.push(Share { key_package: kp });
    }
    let mut viewing_seed = [0u8; 32];
    loop {
        rng.fill_bytes(&mut viewing_seed);
        if bool::from(SpendingKey::from_bytes(viewing_seed).is_some()) {
            break;
        }
    }
    let p = Public { n, t, public: group.context("no participants")?, viewing_seed };
    group_ak(&p.public)?;
    Ok((p, shares))
}

/// Two-round FROST signature of `sighash` with the transaction's randomizer `alpha`
/// (the one already bound into the action's `rk` and its proof). Checked with Orchard's own
/// RedPallas verifier against `rk = ak + [alpha]G` before it is returned.
pub fn sign<R: RngCore + CryptoRng>(
    p: &Public,
    signers: &[&Share],
    sighash: &[u8; 32],
    alpha: &[u8; 32],
    rng: &mut R,
) -> Result<[u8; 64]> {
    if signers.len() < p.t as usize {
        bail!("{} signer(s) given, the group needs {}", signers.len(), p.t);
    }
    let mut nonces = BTreeMap::new();
    let mut commitments = BTreeMap::new();
    for s in signers {
        let (n, c) = fr::round1::commit(s.key_package.signing_share(), &mut *rng);
        nonces.insert(*s.key_package.identifier(), n);
        commitments.insert(*s.key_package.identifier(), c);
    }
    let package = fr::SigningPackage::new(commitments, sighash);
    let randomizer = Randomizer::deserialize(alpha).context("alpha is not a Pallas scalar")?;
    let mut parts = BTreeMap::new();
    for s in signers {
        let n = nonces.remove(s.key_package.identifier()).context("nonces")?;
        #[allow(deprecated)]
        let part = frost_rerandomized::sign(&package, &n, &s.key_package, randomizer)?;
        parts.insert(*s.key_package.identifier(), part);
    }
    let params = RandomizedParams::from_randomizer(p.public.verifying_key(), randomizer);
    let sig = fr::rerandomized::aggregate(&package, &parts, &p.public, &params)?;
    let bytes: [u8; 64] = sig.serialize()?.as_slice().try_into().context("signature is not 64 bytes")?;
    verify(p, sighash, alpha, &bytes)?;
    Ok(bytes)
}

/// Orchard's verifier: the signature must verify under `rk = ak + [alpha]G`.
pub fn verify(p: &Public, sighash: &[u8; 32], alpha: &[u8; 32], sig: &[u8; 64]) -> Result<()> {
    let ak = redpallas::VerificationKey::<SpendAuth>::try_from(group_ak(&p.public)?).map_err(|_| anyhow::anyhow!("ak invalid"))?;
    let a = Option::<pasta_curves::pallas::Scalar>::from(ff::PrimeField::from_repr(*alpha)).context("alpha")?;
    ak.randomize(&a)
        .verify(sighash, &redpallas::Signature::<SpendAuth>::from(*sig))
        .map_err(|_| anyhow::anyhow!("signature does not verify under rk"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use ff::{FromUniformBytes, PrimeField};
    use rand::rngs::OsRng;

    fn alpha() -> [u8; 32] {
        let mut w = [0u8; 64];
        OsRng.fill_bytes(&mut w);
        pasta_curves::pallas::Scalar::from_uniform_bytes(&w).to_repr()
    }

    #[test]
    fn any_two_of_three_sign_and_orchard_verifies() {
        let (p, s) = dkg(3, 2, &mut OsRng).unwrap();
        for pair in [[0, 1], [0, 2], [1, 2]] {
            let a = alpha();
            let sig = sign(&p, &[&s[pair[0]], &s[pair[1]]], &[7u8; 32], &a, &mut OsRng).unwrap();
            verify(&p, &[7u8; 32], &a, &sig).unwrap();
            // the same signature does not verify for another sighash or randomizer
            assert!(verify(&p, &[8u8; 32], &a, &sig).is_err());
            assert!(verify(&p, &[7u8; 32], &alpha(), &sig).is_err());
        }
    }

    #[test]
    fn one_treasurer_cannot_sign() {
        let (p, s) = dkg(3, 2, &mut OsRng).unwrap();
        assert!(sign(&p, &[&s[0]], &[1u8; 32], &alpha(), &mut OsRng).is_err());
        // even with the threshold check bypassed, one share alone does not give a valid signature
        let lone = Public { t: 1, ..p.clone() };
        assert!(sign(&lone, &[&s[2]], &[1u8; 32], &alpha(), &mut OsRng).is_err());
    }

    #[test]
    fn group_key_is_the_fvk_ak_and_gives_an_address() {
        let (p, _) = dkg(3, 2, &mut OsRng).unwrap();
        let f = fvk(&p).unwrap();
        assert_eq!(&f.to_bytes()[..32], &group_ak(&p.public).unwrap());
        let _ = f.address_at(0u32, orchard::keys::Scope::External);
    }
}
