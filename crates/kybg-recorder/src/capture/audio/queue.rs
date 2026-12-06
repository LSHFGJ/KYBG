use super::PcmBlock;
use std::collections::VecDeque;

const MAX_BLOCKS: usize = 2048;
const MAX_SAMPLES: usize = 48_000 * 2 * 12;

#[derive(Default)]
pub struct Queue {
    blocks: VecDeque<PcmBlock>,
    samples: usize,
    pub terminal: Option<String>,
    pub stopped: bool,
    pub dropped: u64,
}

impl Queue {
    pub fn push(&mut self, block: PcmBlock) -> Result<(), &'static str> {
        if block.samples.len() > MAX_SAMPLES {
            return Err("Audio packet exceeds queue capacity");
        }
        if self
            .blocks
            .back()
            .is_some_and(|last| block.ticks < last.ticks)
        {
            return Err("Audio timestamps are out of order");
        }
        while self.blocks.len() >= MAX_BLOCKS || self.samples + block.samples.len() > MAX_SAMPLES {
            if let Some(old) = self.blocks.pop_front() {
                self.samples -= old.samples.len();
                self.dropped = self.dropped.saturating_add(1);
            }
        }
        self.samples += block.samples.len();
        self.blocks.push_back(block);
        Ok(())
    }

    pub fn pop(&mut self) -> Option<PcmBlock> {
        let block = self.blocks.pop_front()?;
        self.samples -= block.samples.len();
        Some(block)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_recent_blocks_in_order_with_bounded_memory() {
        let mut q = Queue::default();
        for i in 0..(MAX_BLOCKS + 20) {
            q.push(PcmBlock {
                ticks: i as u64,
                samples: vec![1, 2],
            })
            .unwrap();
        }
        assert_eq!(20, q.dropped);
        assert_eq!(Some(20), q.pop().map(|b| b.ticks));
        assert_eq!(MAX_BLOCKS - 1, q.blocks.len());
        assert_eq!((MAX_BLOCKS - 1) * 2, q.samples);
    }

    #[test]
    fn five_seconds_of_packets_fit_before_first_frame() {
        let mut q = Queue::default();
        for i in 0..600 {
            q.push(PcmBlock {
                ticks: i * 100_000,
                samples: vec![1; 960],
            })
            .unwrap();
        }
        assert_eq!(0, q.dropped);
        assert_eq!(600, q.blocks.len());
    }

    #[test]
    fn limits_samples_and_rejects_reordering() {
        let mut q = Queue::default();
        q.push(PcmBlock {
            ticks: 1,
            samples: vec![0; MAX_SAMPLES],
        })
        .unwrap();
        q.push(PcmBlock {
            ticks: 2,
            samples: vec![0; 2],
        })
        .unwrap();
        assert_eq!(1, q.dropped);
        assert!(
            q.push(PcmBlock {
                ticks: 1,
                samples: vec![0; 2]
            })
            .is_err()
        );
        assert!(
            q.push(PcmBlock {
                ticks: 3,
                samples: vec![0; MAX_SAMPLES + 1]
            })
            .is_err()
        );
    }
}
