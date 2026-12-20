//! The group's watch-and-build wallet: zcash_client_sqlite holding ONLY the group's full
//! viewing key, synced over lightwalletd. It can see notes and build a transaction, but it
//! cannot authorize one: every spend in the PCZT waits for a FROST signature of the group.
//!
//! Flow of `send`: proposal -> PCZT -> Halo 2 proof -> for each real spend read (sighash,
//! alpha) -> 2-of-3 FROST signature -> apply -> extract (full consensus checks, proof and
//! signatures verified) -> broadcast through lightwalletd.
//! The approach follows the public zcash_client_backend / pczt APIs; an independent
//! implementation of the same idea exists in github.com/mmoldabe-dev/QOR (spike-frost).

use std::path::Path;

use anyhow::{anyhow, bail, Context, Result};
use rand_core10::UnwrapErr;
use rand10::rngs::SysRng;
use serde::Serialize;
use tonic::transport::{Channel, ClientTlsConfig};
use zcash_client_backend::data_api::wallet::{
    create_pczt_from_proposal, extract_and_store_transaction_from_pczt, propose_standard_transfer_to_address,
    ConfirmationsPolicy,
};
use zcash_client_backend::data_api::{AccountBirthday, AccountPurpose, WalletRead, WalletWrite};
use zcash_client_backend::fees::StandardFeeRule;
use zcash_client_backend::proposal::MaxTransactionSize;
use zcash_client_backend::proto::service::{self, compact_tx_streamer_client::CompactTxStreamerClient};
use zcash_client_backend::util::SystemClock;
use zcash_client_backend::wallet::OvkPolicy;
use zcash_client_sqlite::WalletDb;
use zcash_keys::address::Address;
use zcash_keys::keys::UnifiedFullViewingKey;
use zcash_primitives::transaction::builder::BundlePadding;
use zcash_protocol::consensus::{Network, Parameters as _};
use zcash_protocol::value::Zatoshis;
use zcash_protocol::ShieldedPool;

use crate::cache::Blocks;
use crate::group::{self, Public, Share};

pub const NETWORK: Network = Network::TestNetwork;
type Db = WalletDb<rusqlite::Connection, Network, SystemClock, UnwrapErr<SysRng>>;

pub async fn connect(url: &str) -> Result<CompactTxStreamerClient<Channel>> {
    let ch = Channel::from_shared(url.to_string())?
        .tls_config(ClientTlsConfig::new().with_webpki_roots())?
        .connect()
        .await
        .with_context(|| format!("cannot reach lightwalletd {url}"))?;
    Ok(CompactTxStreamerClient::new(ch))
}

fn open(path: &Path) -> Result<Db> {
    WalletDb::for_path(path, NETWORK, SystemClock, UnwrapErr(SysRng)).context("open wallet db")
}

pub async fn init(path: &Path, c: &mut CompactTxStreamerClient<Channel>, ufvk: &UnifiedFullViewingKey) -> Result<u64> {
    let mut db = open(path)?;
    zcash_client_sqlite::wallet::init::init_wallet_db(&mut db, None).map_err(|e| anyhow!("init_wallet_db: {e}"))?;
    let tip = c.get_latest_block(service::ChainSpec {}).await?.into_inner().height;
    let h = tip.saturating_sub(5);
    let ts = c.get_tree_state(service::BlockId { height: h, hash: vec![] }).await?.into_inner();
    let birthday = AccountBirthday::from_treestate(ts, None).map_err(|e| anyhow!("birthday: {e:?}"))?;
    db.import_account_ufvk("treasury", ufvk, &birthday, AccountPurpose::Spending { derivation: None }, None)
        .map_err(|e| anyhow!("import_account_ufvk: {e}"))?;
    Ok(h + 1)
}

pub async fn sync(path: &Path, c: &mut CompactTxStreamerClient<Channel>) -> Result<()> {
    let mut db = open(path)?;
    let cache = Blocks::default();
    zcash_client_backend::sync::run(c, &NETWORK, &cache, &mut db, 1000)
        .await
        .map_err(|e| anyhow!("sync: {e}"))
}

pub fn balance(path: &Path) -> Result<(u64, u64, u32, u32)> {
    let db = open(path)?;
    let s = db
        .get_wallet_summary(ConfirmationsPolicy::MIN)
        .map_err(|e| anyhow!("summary: {e}"))?
        .context("wallet not synced yet")?;
    let b = s.account_balances().values().next().context("no account")?;
    Ok((b.spendable_value().into_u64(), b.total().into_u64(), s.fully_scanned_height().into(), s.chain_tip_height().into()))
}

#[derive(Serialize)]
pub struct SignedSpend {
    pub pool: &'static str,
    pub action: usize,
    pub sighash: String,
    pub alpha: String,
    pub signature: String,
}

#[derive(Serialize)]
pub struct Receipt {
    pub txid: String,
    pub network: &'static str,
    pub signers: Vec<u16>,
    pub group_key_ak: String,
    pub fee_zat: u64,
    pub amount_zat: u64,
    pub to: String,
    pub spends: Vec<SignedSpend>,
    pub raw_tx_bytes: usize,
}

pub async fn send(
    path: &Path,
    c: &mut CompactTxStreamerClient<Channel>,
    p: &Public,
    signers: &[&Share],
    signer_ids: Vec<u16>,
    to: &str,
    amount: u64,
) -> Result<Receipt> {
    let mut db = open(path)?;
    let account = *db.get_account_ids().map_err(|e| anyhow!("{e}"))?.first().context("no account")?;
    let to_addr = Address::decode(&NETWORK, to).context("recipient address not parsed")?;
    let proposal = propose_standard_transfer_to_address::<_, _, std::convert::Infallible>(
        &mut db,
        &NETWORK,
        StandardFeeRule::Zip317,
        account,
        ConfirmationsPolicy::MIN,
        &to_addr,
        Zatoshis::from_u64(amount).map_err(|_| anyhow!("amount out of range"))?,
        None,
        None,
        ShieldedPool::Ironwood,
        MaxTransactionSize::ZIP_273_DEFAULT,
        None,
        None,
    )
    .map_err(|e| anyhow!("proposal: {e}"))?;
    let fee = proposal.steps().first().balance().fee_required().into_u64();
    eprintln!("fee {fee} zat");

    let pczt = create_pczt_from_proposal::<_, _, std::convert::Infallible, _, std::convert::Infallible, _>(
        &mut db,
        &NETWORK,
        &SystemClock,
        &mut UnwrapErr(SysRng),
        account,
        OvkPolicy::Sender,
        &proposal,
        None,
        BundlePadding::DEFAULT,
    )
    .map_err(|e| anyhow!("create_pczt: {e}"))?;

    let branch = zcash_protocol::consensus::BranchId::try_from(*pczt.global().consensus_branch_id())
        .map_err(|e| anyhow!("branch: {e}"))?;
    let cv = zcash_primitives::transaction::components::orchard::bundle_version_for_branch(branch, orchard::ValuePool::Orchard)
        .context("no Orchard bundle version for this branch")?
        .circuit_version();
    let pk = zcash_primitives::transaction::builder::cached_orchard_proving_key(cv);
    let t0 = std::time::Instant::now();
    let proven = pczt::roles::prover::Prover::new(pczt)
        .map_err(|e| anyhow!("prover: {e:?}"))?
        .create_orchard_proof(UnwrapErr(SysRng), pk)
        .map_err(|e| anyhow!("orchard proof: {e:?}"))?
        .create_ironwood_proof(UnwrapErr(SysRng), pk)
        .map_err(|e| anyhow!("ironwood proof: {e:?}"))?
        .finish();
    eprintln!("Halo 2 proof {:.1} s", t0.elapsed().as_secs_f32());

    // Real spends still lack a signature (dummy spends were signed by the IO finalizer).
    let mut todo: Vec<(&'static str, usize, [u8; 32])> = Vec::new();
    let collect = |pool: &'static str, todo: &mut Vec<_>, bundle: &mut orchard::pczt::Bundle| -> Result<()> {
        for (i, a) in bundle.actions_mut().iter().enumerate() {
            if a.spend().spend_auth_sig().is_none() {
                let alpha = a.spend().alpha().context("spend has no alpha")?;
                todo.push((pool, i, ff::PrimeField::to_repr(&alpha)));
            }
        }
        Ok(())
    };
    let mut todo_o = Vec::new();
    let mut todo_i = Vec::new();
    let proven = pczt::roles::low_level_signer::Signer::new(proven)
        .map_err(|e| anyhow!("low-level signer: {e:?}"))?
        .sign_orchard_with::<anyhow::Error, _>(|_, b, _| collect("orchard", &mut todo_o, b))
        .map_err(|e| anyhow!("read orchard alpha: {e:?}"))?
        .sign_ironwood_with::<anyhow::Error, _>(|_, b, _| collect("ironwood", &mut todo_i, b))
        .map_err(|e| anyhow!("read ironwood alpha: {e:?}"))?
        .finish();
    todo.extend(todo_o);
    todo.extend(todo_i);
    if todo.is_empty() {
        bail!("no spend waits for a signature");
    }

    let mut signer = pczt::roles::signer::Signer::new(proven, NETWORK.network_type()).map_err(|e| anyhow!("signer: {e:?}"))?;
    let mut spends = Vec::new();
    let mut rng = rand::rngs::OsRng;
    for (pool, index, alpha) in &todo {
        let sighash = match *pool {
            "orchard" => signer.orchard_sighash(*index),
            _ => signer.ironwood_sighash(*index),
        }
        .map_err(|e| anyhow!("sighash: {e:?}"))?;
        let sig = group::sign(p, signers, &sighash, alpha, &mut rng)?;
        let rp = orchard::primitives::redpallas::Signature::from(sig);
        match *pool {
            "orchard" => signer.apply_orchard_signature(*index, rp),
            _ => signer.apply_ironwood_signature(*index, rp),
        }
        .map_err(|e| anyhow!("apply signature {pool}#{index}: {e:?}"))?;
        spends.push(SignedSpend {
            pool,
            action: *index,
            sighash: hex::encode(sighash),
            alpha: hex::encode(alpha),
            signature: hex::encode(sig),
        });
    }
    let authorized = signer.finish();

    let vk = orchard::circuit::VerifyingKey::build(cv);
    let txid = extract_and_store_transaction_from_pczt::<_, std::convert::Infallible>(
        &mut db,
        &SystemClock,
        &mut UnwrapErr(SysRng),
        authorized,
        None,
        Some(&vk),
    )
    .map_err(|e| anyhow!("extract: {e}"))?;
    let tx = db.get_transaction(txid).map_err(|e| anyhow!("{e}"))?.context("transaction not stored")?;
    let mut raw = Vec::new();
    tx.write(&mut raw)?;
    let resp = c.send_transaction(service::RawTransaction { data: raw.clone(), height: 0 }).await?.into_inner();
    if resp.error_code != 0 {
        bail!("lightwalletd rejected the transaction: {} {}", resp.error_code, resp.error_message);
    }
    Ok(Receipt {
        txid: txid.to_string(),
        network: "testnet",
        signers: signer_ids,
        group_key_ak: hex::encode(group::group_ak(&p.public)?),
        fee_zat: fee,
        amount_zat: amount,
        to: to.to_string(),
        spends,
        raw_tx_bytes: raw.len(),
    })
}
