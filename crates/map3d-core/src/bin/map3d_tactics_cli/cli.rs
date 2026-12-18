use std::path::PathBuf;

const DEFAULT_VARIANT: &str = "zstd";
const DEFAULT_BUDGET_MB: usize = 1536;
const BYTES_PER_MB: usize = 1024 * 1024;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CliConfig {
    pub pack_dir: PathBuf,
    pub map_slug: String,
    pub variant: String,
    pub budget_bytes: usize,
}

pub fn parse_args<I: IntoIterator<Item = String>>(args: I) -> Result<CliConfig, String> {
    let mut pack_dir: Option<PathBuf> = None;
    let mut map_slug: Option<String> = None;
    let mut variant = DEFAULT_VARIANT.to_string();
    let mut budget_mb = DEFAULT_BUDGET_MB;
    let mut iter = args.into_iter();

    while let Some(flag) = iter.next() {
        match flag.as_str() {
            "--pack-dir" => pack_dir = Some(PathBuf::from(next_value(&mut iter, "--pack-dir")?)),
            "--map" => map_slug = Some(next_value(&mut iter, "--map")?),
            "--variant" => variant = next_value(&mut iter, "--variant")?,
            "--budget-mb" => budget_mb = parse_budget_mb(&next_value(&mut iter, "--budget-mb")?)?,
            other => return Err(format!("unknown argument: {other}")),
        }
    }

    let pack_dir = pack_dir
        .filter(|p| !p.as_os_str().is_empty())
        .ok_or_else(|| "missing required argument: --pack-dir <PATH>".to_string())?;
    let map_slug = map_slug
        .filter(|m| !m.is_empty())
        .ok_or_else(|| "missing required argument: --map <SLUG>".to_string())?;
    let budget_bytes = budget_mb
        .checked_mul(BYTES_PER_MB)
        .ok_or_else(|| format!("--budget-mb overflow: {budget_mb}"))?;

    Ok(CliConfig {
        pack_dir,
        map_slug,
        variant,
        budget_bytes,
    })
}

fn next_value(iter: &mut impl Iterator<Item = String>, flag: &str) -> Result<String, String> {
    iter.next()
        .ok_or_else(|| format!("missing value for {flag}"))
}

fn parse_budget_mb(raw: &str) -> Result<usize, String> {
    let mb: usize = raw
        .parse()
        .map_err(|_| format!("invalid --budget-mb value: {raw}"))?;
    if mb == 0 {
        return Err("--budget-mb must be greater than 0".to_string());
    }
    Ok(mb)
}
