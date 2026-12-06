mod activation;
mod process;
mod queue;
mod worker;

use queue::Queue;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, mpsc};
use std::thread::{self, JoinHandle};
use std::time::Duration;

const START_TIMEOUT: Duration = Duration::from_secs(10);

pub struct PcmBlock {
    pub ticks: u64,
    pub samples: Vec<i16>,
}

pub struct GameAudio {
    queue: Arc<Mutex<Queue>>,
    cancel: Arc<AtomicBool>,
    worker: Option<JoinHandle<()>>,
}

impl GameAudio {
    pub fn open(pid: u32) -> super::Result<Self> {
        if pid == 0 {
            return Err("Invalid audio target process".into());
        }
        let (ready_tx, ready_rx) = mpsc::sync_channel(1);
        let cancel = Arc::new(AtomicBool::new(false));
        let queue = Arc::new(Mutex::new(Queue::default()));
        let state = worker::State {
            ready: ready_tx,
            cancel: Arc::clone(&cancel),
            queue: Arc::clone(&queue),
        };
        let worker = thread::Builder::new()
            .name("game-audio".into())
            .spawn(move || worker::run(pid, state))?;
        match ready_rx.recv_timeout(START_TIMEOUT) {
            Ok(Ok(())) => Ok(Self {
                queue,
                cancel,
                worker: Some(worker),
            }),
            Ok(Err(error)) => {
                cancel.store(true, Ordering::Release);
                Err(error)
            }
            Err(_) => {
                cancel.store(true, Ordering::Release);
                Err("Audio initialization timed out or worker stopped".into())
            }
        }
    }

    pub fn failure(&self) -> super::Result<Option<String>> {
        let queue = self.queue.lock().map_err(|_| "Audio queue unavailable")?;
        if let Some(error) = &queue.terminal {
            return Ok(Some(error.clone()));
        }
        if !queue.stopped
            && self
                .worker
                .as_ref()
                .is_some_and(|worker| worker.is_finished())
        {
            return Ok(Some("Audio capture worker stopped unexpectedly".into()));
        }
        Ok(None)
    }

    pub fn try_next(&mut self) -> super::Result<Option<PcmBlock>> {
        let mut queue = self.queue.lock().map_err(|_| "Audio queue unavailable")?;
        if let Some(block) = queue.pop() {
            return Ok(Some(block));
        }
        if let Some(error) = &queue.terminal {
            return Err(error.clone().into());
        }
        if !queue.stopped
            && self
                .worker
                .as_ref()
                .is_some_and(|worker| worker.is_finished())
        {
            return Err("Audio capture worker stopped unexpectedly".into());
        }
        Ok(None)
    }
}

impl Drop for GameAudio {
    fn drop(&mut self) {
        self.cancel.store(true, Ordering::Release);
        // Native calls have no cancellation guarantee. Never block the caller on driver shutdown.
        self.worker.take();
    }
}
