//! In-memory compact-block cache for the lightwalletd sync (the group wallet is small and
//! short-lived, so nothing is written to disk but the wallet database itself).

use std::collections::BTreeMap;
use std::sync::Mutex;

use async_trait::async_trait;
use zcash_client_backend::data_api::chain::{error, BlockCache, BlockSource};
use zcash_client_backend::data_api::scanning::ScanRange;
use zcash_client_backend::proto::compact_formats::CompactBlock;
use zcash_protocol::consensus::BlockHeight;

#[derive(Debug)]
pub struct CacheError(String);

impl std::fmt::Display for CacheError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for CacheError {}

#[derive(Default)]
pub struct Blocks(Mutex<BTreeMap<u64, CompactBlock>>);

impl Blocks {
    fn guard(&self) -> Result<std::sync::MutexGuard<'_, BTreeMap<u64, CompactBlock>>, CacheError> {
        self.0.lock().map_err(|_| CacheError("block cache lock poisoned".into()))
    }
}

impl BlockSource for Blocks {
    type Error = CacheError;

    fn with_blocks<F, WalletErrT>(
        &self,
        from: Option<BlockHeight>,
        limit: Option<usize>,
        mut with_block: F,
    ) -> Result<(), error::Error<WalletErrT, Self::Error>>
    where
        F: FnMut(CompactBlock) -> Result<(), error::Error<WalletErrT, Self::Error>>,
    {
        let start = from.map(u64::from).unwrap_or(0);
        let blocks: Vec<CompactBlock> = {
            let g = self.guard().map_err(error::Error::BlockSource)?;
            g.range(start..).take(limit.unwrap_or(usize::MAX)).map(|(_, b)| b.clone()).collect()
        };
        for b in blocks {
            with_block(b)?;
        }
        Ok(())
    }
}

#[async_trait]
impl BlockCache for Blocks {
    fn get_tip_height(&self, range: Option<&ScanRange>) -> Result<Option<BlockHeight>, Self::Error> {
        let g = self.guard()?;
        let top = match range {
            Some(r) => g
                .range(u64::from(r.block_range().start)..u64::from(r.block_range().end))
                .next_back()
                .map(|(h, _)| *h),
            None => g.keys().next_back().copied(),
        };
        Ok(top.map(|h| BlockHeight::from_u32(h as u32)))
    }

    async fn read(&self, range: &ScanRange) -> Result<Vec<CompactBlock>, Self::Error> {
        let g = self.guard()?;
        Ok(g.range(u64::from(range.block_range().start)..u64::from(range.block_range().end))
            .map(|(_, b)| b.clone())
            .collect())
    }

    async fn insert(&self, blocks: Vec<CompactBlock>) -> Result<(), Self::Error> {
        let mut g = self.guard()?;
        for b in blocks {
            g.insert(b.height, b);
        }
        Ok(())
    }

    async fn delete(&self, range: ScanRange) -> Result<(), Self::Error> {
        let mut g = self.guard()?;
        g.retain(|h, _| !range.block_range().contains(&BlockHeight::from_u32(*h as u32)));
        Ok(())
    }
}
