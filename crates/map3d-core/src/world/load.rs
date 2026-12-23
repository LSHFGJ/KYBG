use crate::{Cell, Error, Result, Tile, atlas::Atlas};
use std::{
    collections::BTreeMap,
    sync::{
        Arc, Mutex,
        atomic::{AtomicUsize, Ordering},
    },
    thread,
};

struct Work<'a> {
    atlas: &'a Atlas,
    cells: &'a [Cell],
    next: AtomicUsize,
    slots: Mutex<Vec<Option<Result<Arc<Tile>>>>>,
}

impl Work<'_> {
    fn run(&self) {
        loop {
            let idx = self.next.fetch_add(1, Ordering::Relaxed);
            let Some(&cell) = self.cells.get(idx) else {
                break;
            };
            let result = self.atlas.load(cell).map(Arc::new);
            let failed = result.is_err();
            if let Ok(mut guard) = self.slots.lock() {
                guard[idx] = Some(result);
            }
            if failed {
                self.next.store(self.cells.len(), Ordering::Relaxed);
                break;
            }
        }
    }
}

fn collect(
    cells: &[Cell],
    results: Vec<Option<Result<Arc<Tile>>>>,
) -> Result<BTreeMap<Cell, Arc<Tile>>> {
    if let Some(err) = results
        .iter()
        .find_map(|item| item.as_ref()?.as_ref().err().copied())
    {
        return Err(err);
    }
    let mut map = BTreeMap::new();
    for (&cell, item) in cells.iter().zip(results) {
        map.insert(cell, item.ok_or(Error::Io)??);
    }
    Ok(map)
}

pub fn load_tiles(atlas: &Atlas, missing: &[Cell]) -> Result<BTreeMap<Cell, Arc<Tile>>> {
    let cpus = thread::available_parallelism().map_or(4, |n| n.get());
    let count = missing.len().min(cpus.clamp(1, 8));
    if count == 0 {
        return Ok(BTreeMap::new());
    }
    if count == 1 {
        let mut map = BTreeMap::new();
        for &cell in missing {
            map.insert(cell, Arc::new(atlas.load(cell)?));
        }
        return Ok(map);
    }
    let work = Work {
        atlas,
        cells: missing,
        next: AtomicUsize::new(0),
        slots: Mutex::new((0..missing.len()).map(|_| None).collect()),
    };
    let panicked = thread::scope(|s| {
        let handles: Vec<_> = (0..count - 1).map(|_| s.spawn(|| work.run())).collect();
        work.run();
        handles.into_iter().any(|h| h.join().is_err())
    });
    if panicked {
        return Err(Error::Io);
    }
    let results = work.slots.into_inner().map_err(|_| Error::Io)?;
    collect(missing, results)
}
