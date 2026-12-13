use crate::{Error::Format, Point, Result, bytes, envelope::Input, require};

pub struct LineList {
    pub positions: Vec<Point>,
    pub indices: Vec<u32>,
}

impl LineList {
    fn read(input: &mut Input) -> Result<Self> {
        let n = input.count()?;
        let count = input.count()?;
        let total = n as u64 * 12 + count as u64 * 4;
        require(n > 0 && count > 0 && count.is_multiple_of(2) && total <= input.0.len() as u64)?;
        let positions = (0..n).map(|_| input.point()).collect::<Result<_>>()?;
        let mut indices = Vec::with_capacity(count);
        for _ in 0..count {
            let i = input.word()?;
            require((i as usize) < n)?;
            indices.push(i);
        }
        Ok(Self { positions, indices })
    }
}

#[derive(Default)]
pub(crate) struct Original {
    offset: Option<Point>,
    corrections: Vec<(u32, f32)>,
    pub lines: Vec<LineList>,
}

fn restore(input: &mut Input, positions: &mut [Point]) -> Result<()> {
    require(input.take(4)? == b"XOR1")?;
    let scalars = positions.len() * 3;
    let planes = input.take(scalars * 4)?;
    for (i, v) in positions.iter_mut().flatten().enumerate() {
        let bits = std::array::from_fn(|j| planes[i + j * scalars]);
        let corrected = f32::from_bits(v.to_bits() ^ u32::from_le_bytes(bits));
        require((corrected - *v).abs() < 0.002)?;
        *v = corrected;
    }
    Ok(())
}

impl Original {
    pub fn read(&mut self, input: &mut Input, positions: &mut [Point]) -> Result<()> {
        if input.0.is_empty() {
            return Ok(());
        }
        restore(input, positions)?;
        if input.0.is_empty() {
            return Ok(());
        }
        require(input.take(4)? == b"SRC1")?;
        let offset = input.point()?;
        self.offset = Some(offset);
        let n = input.count()?;
        require(n <= positions.len() * 3 && n <= input.0.len() / 8)?;
        for _ in 0..n {
            let id = input.word()?;
            let raw = input.float()?;
            let i = id as usize;
            let local = positions.get(i / 3).ok_or(Format)?[i % 3];
            require(raw - offset[i % 3] == local)?;
            require(self.corrections.last().is_none_or(|&(prev, _)| prev < id))?;
            self.corrections.push((id, raw));
        }
        if !input.0.is_empty() {
            require(input.take(4)? == b"LIN1")?;
            let count = input.count()?;
            require(count > 0 && count <= input.0.len() / 28)?;
            for _ in 0..count {
                self.lines.push(LineList::read(input)?);
            }
        }
        require(input.0.is_empty())
    }

    pub fn position(&self, id: usize, local: Point) -> Option<Point> {
        let offset = self.offset?;
        Some(std::array::from_fn(|axis| {
            let lane = (id * 3 + axis) as u32;
            match self.corrections.binary_search_by_key(&lane, |p| p.0) {
                Ok(i) => self.corrections[i].1,
                Err(_) => local[axis] + offset[axis],
            }
        }))
    }

    pub fn heap_bytes(&self) -> usize {
        bytes(&self.corrections)
            + bytes(&self.lines)
            + self
                .lines
                .iter()
                .map(|line| bytes(&line.positions) + bytes(&line.indices))
                .sum::<usize>()
    }
}
