#![forbid(unsafe_code)]

mod frame;
mod protocol;

pub use frame::{MAX_FRAME_LEN, read_frame, write_frame};
pub use protocol::dispatch;
