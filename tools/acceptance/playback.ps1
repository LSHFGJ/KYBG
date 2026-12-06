param([Parameter(Mandatory = $true)][string]$Path)

$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Playback requires an STA thread.' }
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase
Add-Type -ReferencedAssemblies PresentationCore,WindowsBase -TypeDefinition @'
using System;
using System.Diagnostics;
using System.Windows.Media;
using System.Windows.Threading;

public static class AcceptancePlayback {
    static void Pump(int milliseconds) {
        var frame = new DispatcherFrame();
        var timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(milliseconds) };
        timer.Tick += (sender, args) => { timer.Stop(); frame.Continue = false; };
        timer.Start();
        Dispatcher.PushFrame(frame);
    }

    public static string Check(string path) {
        var player = new MediaPlayer { Volume = 0, IsMuted = true };
        bool opened = false;
        string failure = null;
        player.MediaOpened += (sender, args) => opened = true;
        player.MediaFailed += (sender, args) => failure = args.ErrorException == null ? "Unknown media error" : args.ErrorException.Message;
        try {
            player.Open(new Uri(path, UriKind.Absolute));
            var wait = Stopwatch.StartNew();
            while (!opened && failure == null && wait.Elapsed < TimeSpan.FromSeconds(12)) Pump(100);
            if (!opened || failure != null) throw new InvalidOperationException("Media did not open: " + failure);
            if (player.NaturalVideoWidth <= 0 || player.NaturalVideoHeight <= 0 ||
                !player.NaturalDuration.HasTimeSpan || player.NaturalDuration.TimeSpan <= TimeSpan.Zero)
                throw new InvalidOperationException("Missing video dimensions or duration");
            double duration = player.NaturalDuration.TimeSpan.TotalSeconds;
            double target = duration / 2;
            double progress = Math.Min(0.15, duration / 8);
            player.Play();
            player.Position = TimeSpan.FromSeconds(target);
            wait.Restart();
            double first = -1;
            while (wait.Elapsed < TimeSpan.FromSeconds(10) && failure == null) {
                Pump(100);
                double current = player.Position.TotalSeconds;
                if (current > duration + 0.1 || current > target + wait.Elapsed.TotalSeconds + 1)
                    throw new InvalidOperationException("Playback position is implausible");
                if (first < 0 && current >= target - 0.25 && current <= target + 1) first = current;
                if (first >= 0 && current > first + progress && current > target + progress)
                    return String.Format("width={0} height={1} duration_s={2:F3} seek_s={3:F3} position_s={4:F3}",
                        player.NaturalVideoWidth, player.NaturalVideoHeight, duration, target, current);
            }
            throw new InvalidOperationException("Playback did not advance after seek: " + failure);
        } finally {
            player.Stop();
            player.Close();
        }
    }
}
'@
$file = (Resolve-Path -LiteralPath $Path -ErrorAction Stop).ProviderPath
[AcceptancePlayback]::Check($file)
