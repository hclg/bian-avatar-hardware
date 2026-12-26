using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

// Standalone offline exporter. All input is local, output is a new directory.
internal static class Export
{
    const int Size = 180;
    // In row-major order across the three atlases. Keep the facial poses
    // independent of the names available in the V3 protocol.
    enum Pose {
        Idle, EyesClosed, Sleep, Happy, Laugh, Wink, Love, Shy, Think, Surprise, Cry, Angry,
        Confident, Berry, Peace, Cool, Silly, Kiss, Confused, Shock, Sad, Listen, TalkO, TalkA,
        Blink, Left, Right, ListenBlink, Smile, Chuckle, Yawn, Ponder, Wave, Cheer, Bored, Nod
    }
    record Frame(Pose Face, int Delay);
    static Frame F(Pose face, int delay) => new(face, delay);
    // GIF delays are in centiseconds. Pauses and the occasional double blink
    // keep the idle animation from looking like a repeating metronome.
    static readonly Dictionary<string, Frame[]> Tracks = new() {
        ["neutral"] = [F(Pose.Idle,180), F(Pose.Blink,10), F(Pose.EyesClosed,11), F(Pose.Idle,142),
            F(Pose.Left,56), F(Pose.Smile,158), F(Pose.Blink,10), F(Pose.EyesClosed,11), F(Pose.Idle,25),
            F(Pose.EyesClosed,12), F(Pose.Idle,214), F(Pose.Right,68), F(Pose.Smile,140)],
        ["relaxed"] = [F(Pose.EyesClosed,141), F(Pose.EyesClosed,106), F(Pose.Blink,15),
            F(Pose.Smile,113), F(Pose.Blink,13), F(Pose.EyesClosed,111)],
        ["sleepy"] = [F(Pose.Sleep,106), F(Pose.Sleep,95), F(Pose.Sleep,64), F(Pose.Yawn,46),
            F(Pose.Yawn,56), F(Pose.EyesClosed,46), F(Pose.Sleep,115), F(Pose.Sleep,136)],
        ["happy"] = [F(Pose.Happy,45), F(Pose.Happy,30), F(Pose.Chuckle,32), F(Pose.Happy,42),
            F(Pose.Happy,40), F(Pose.Smile,69)],
        ["laughing"] = [F(Pose.Laugh,26), F(Pose.Chuckle,20), F(Pose.Laugh,24), F(Pose.Chuckle,21),
            F(Pose.Laugh,42), F(Pose.Happy,59)],
        ["winking"] = [F(Pose.Wink,25), F(Pose.Wink,25), F(Pose.Wink,30), F(Pose.Happy,90),
            F(Pose.Wink,32), F(Pose.Happy,66)],
        ["loving"] = [F(Pose.Love,28), F(Pose.Love,30), F(Pose.Love,28), F(Pose.Love,30),
            F(Pose.Love,28), F(Pose.Love,28), F(Pose.Love,30), F(Pose.Love,32)],
        ["embarrassed"] = [F(Pose.Shy,56), F(Pose.Shy,58), F(Pose.Shy,46), F(Pose.Nod,62),
            F(Pose.Shy,54), F(Pose.Shy,52)],
        ["thinking"] = [F(Pose.Think,34), F(Pose.Think,35), F(Pose.Think,43), F(Pose.Ponder,46),
            F(Pose.Ponder,35), F(Pose.Ponder,42), F(Pose.Think,46), F(Pose.Think,40)],
        ["surprised"] = [F(Pose.Surprise,24), F(Pose.Surprise,28), F(Pose.Surprise,44),
            F(Pose.Blink,12), F(Pose.Surprise,47), F(Pose.Surprise,33)],
        ["crying"] = [F(Pose.Cry,25), F(Pose.Cry,22), F(Pose.Cry,18), F(Pose.Cry,17),
            F(Pose.Cry,16), F(Pose.Cry,15), F(Pose.Sad,40), F(Pose.Sad,38)],
        ["angry"] = [F(Pose.Angry,22), F(Pose.Angry,21), F(Pose.Angry,25), F(Pose.Angry,29),
            F(Pose.Angry,32), F(Pose.Angry,35), F(Pose.Angry,36), F(Pose.Angry,39)],
        ["confident"] = [F(Pose.Confident,28), F(Pose.Confident,29), F(Pose.Confident,37),
            F(Pose.Confident,38), F(Pose.Wink,28), F(Pose.Confident,64)],
        ["delicious"] = [F(Pose.Berry,42), F(Pose.Berry,46), F(Pose.Berry,39), F(Pose.Berry,38),
            F(Pose.Happy,52), F(Pose.Happy,48)],
        ["funny"] = [F(Pose.Peace,42), F(Pose.Peace,31), F(Pose.Peace,25), F(Pose.Chuckle,42),
            F(Pose.Chuckle,42), F(Pose.Peace,55)],
        ["cool"] = [F(Pose.Cool,40), F(Pose.Cool,22), F(Pose.Cool,18), F(Pose.Cool,18),
            F(Pose.Cool,19), F(Pose.Cool,62), F(Pose.Cool,75)],
        ["silly"] = [F(Pose.Silly,28), F(Pose.Silly,26), F(Pose.Silly,30), F(Pose.Wink,48),
            F(Pose.Wink,27), F(Pose.Silly,30)],
        ["kissy"] = [F(Pose.Kiss,23), F(Pose.Kiss,22), F(Pose.Kiss,22), F(Pose.Kiss,26),
            F(Pose.Kiss,28), F(Pose.Kiss,25), F(Pose.Smile,48), F(Pose.Smile,35)],
        ["confused"] = [F(Pose.Confused,32), F(Pose.Confused,32), F(Pose.Confused,36),
            F(Pose.Ponder,46), F(Pose.Ponder,42), F(Pose.Confused,57)],
        ["shocked"] = [F(Pose.Shock,19), F(Pose.Shock,21), F(Pose.Shock,20),
            F(Pose.Shock,29), F(Pose.Surprise,51), F(Pose.Surprise,45)],
        ["sad"] = [F(Pose.Sad,52), F(Pose.Sad,40), F(Pose.Sad,43), F(Pose.Sad,45),
            F(Pose.Sad,49), F(Pose.Sad,64)],
        // Additional names are dormant until explicitly requested by a host.
        ["listening"] = [F(Pose.Listen,38), F(Pose.Listen,41), F(Pose.Listen,46), F(Pose.ListenBlink,12),
            F(Pose.Listen,44), F(Pose.Listen,50), F(Pose.Listen,40), F(Pose.Listen,36)],
        ["speaking"] = [F(Pose.TalkO,13), F(Pose.TalkA,16), F(Pose.Smile,13), F(Pose.TalkO,12),
            F(Pose.Smile,16), F(Pose.TalkA,13), F(Pose.TalkO,12), F(Pose.TalkA,14),
            F(Pose.Smile,18), F(Pose.EyesClosed,11), F(Pose.Smile,26)],
        ["greeting"] = [F(Pose.Wave,27), F(Pose.Wave,31), F(Pose.Wave,28), F(Pose.Wave,26),
            F(Pose.Wave,27), F(Pose.Happy,53), F(Pose.Smile,36)],
        ["cheering"] = [F(Pose.Cheer,23), F(Pose.Cheer,21), F(Pose.Cheer,19), F(Pose.Cheer,22),
            F(Pose.Cheer,26), F(Pose.Laugh,29), F(Pose.Cheer,24), F(Pose.Cheer,30)],
        ["bored"] = [F(Pose.Bored,65), F(Pose.Bored,75), F(Pose.Bored,78), F(Pose.Yawn,66),
            F(Pose.Bored,86), F(Pose.Bored,98)],
        ["nodding"] = [F(Pose.Smile,34), F(Pose.EyesClosed,16), F(Pose.Nod,38), F(Pose.EyesClosed,17),
            F(Pose.Smile,42), F(Pose.Smile,70)]
    };

    [STAThread]
    static void Main(string[] args)
    {
        if (args.Length is < 2 or > 3 || Directory.Exists(args[1]))
            throw new ArgumentException("Expected expressions.png, a new output directory and optional preview.gif.");
        if (args.Length == 3 && (!args[2].EndsWith(".gif", StringComparison.OrdinalIgnoreCase) ||
                                 File.Exists(args[2])))
            throw new ArgumentException("Use a fresh preview.gif path.");
        var folder = Path.GetDirectoryName(Path.GetFullPath(args[0]))!;
        var portraits = new List<BitmapSource>();
        foreach (string file in new[]{ args[0], Path.Combine(folder, "expressions-extra.png"),
                                      Path.Combine(folder, "motion.png") })
        {
            using var input = File.OpenRead(file);
            var source = new PngBitmapDecoder(input, BitmapCreateOptions.None, BitmapCacheOption.OnLoad).Frames[0];
            if (source.PixelWidth != 1448 || source.PixelHeight != 1086)
                throw new InvalidDataException("Expected the 4 x 3 Star atlas.");
            for (int i = 0; i < 12; i++)
                portraits.Add(new CroppedBitmap(source, new Int32Rect(i%4 * 362, i/4 * 362, 362, 362)));
        }
        Directory.CreateDirectory(args[1]);
        var montage = new Dictionary<string, List<(byte[], int)>>();
        foreach (var (name, track) in Tracks)
        {
            var frames = new List<(byte[] gif, int delay)>();
            for (int k = 0; k < track.Length; k++)
            {
                var frame = track[k];
                var sprite = portraits[(int)frame.Face];
                frames.Add((Render(sprite, name, k, track.Length), frame.Delay));
            }
            WriteAnimation(Path.Combine(args[1], name + ".gif"), frames);
            if (args.Length == 3) montage[name] = frames;
        }
        // Dedicated, non-warped poses for the audio envelope controller. The
        // original speaking.gif remains available for pre-rendered playback.
        foreach (var (name, pose) in new[] { ("mouth_rest", Pose.Smile),
                                             ("mouth_round", Pose.TalkO),
                                             ("mouth_wide", Pose.TalkA) })
        {
            var still = Render(portraits[(int)pose], "mouth", 0, 1);
            WriteAnimation(Path.Combine(args[1], name + ".gif"), new() { (still, 100) });
        }
        if (args.Length == 3)
        {
            var sample = new List<(byte[], int)>();
            foreach (var (key, length) in new (string, int)[]{
                ("greeting", 6), ("listening", 5), ("thinking", 6), ("speaking", 11),
                ("happy", 4), ("winking", 4), ("cheering", 6), ("loving", 6), ("nodding", 5) })
                sample.AddRange(montage[key].Take(length));
            WriteAnimation(args[2], sample);
        }
        Console.WriteLine($"Verified {Tracks.Count} animations, {Tracks.Values.Sum(t => t.Length)} frames plus 3 mouth poses, 180 x 180");
    }

    static void Accent(DrawingContext dc, string name, int k, int count)
    {
        double t = (double)k / count;
        double pulse = (1 - Math.Cos(2 * Math.PI * t)) / 2;
        Pen edge = new(Brushes.White, 1.1);
        void Dot(double x, double y, double r, Brush tint) =>
            dc.DrawEllipse(tint, edge, new Point(x,y), r,r);
        void Symbol(string data, double x, double y, double size, Brush tint)
        {
            if (size < .1) return;
            dc.PushTransform(new TranslateTransform(x,y));
            dc.PushTransform(new ScaleTransform(size,size));
            dc.DrawGeometry(tint, new Pen(Brushes.White,1/size), Geometry.Parse(data));
            dc.Pop();
            dc.Pop();
        }
        const string star = "M0,-7 L2,-2 7,0 2,2 0,7 -2,2 -7,0 -2,-2 Z";
        const string heart = "M0,6 C-12,-1 -5,-10 0,-5 C5,-10 12,-1 0,6Z";
        const string drop = "M0,-6 C-1,-3 -5,1 -4,3 C-2,7 2,7 4,3 C5,1 1,-3 0,-6Z";
        switch (name)
        {
            case "mouth": break;
            case "neutral":
                if (k is 5 or 10) Symbol(star, 153, 23, .64, Brushes.Gold);
                break;
            case "sleepy": case "relaxed": case "bored":
                for (int j = 0; j < 2; j++)
                {
                    double f = (t + j*.5) % 1;
                    Dot(20 + f*16, 48 - f*37, 1.5 + f*4, Brushes.LightSkyBlue);
                }
                break;
            case "thinking": case "confused":
                for (int j = 0; j < 3; j++)
                    Dot(136 + j*13, 24 - j*5, k%4 == j ? 5 : 2.8,
                        k%4 == j ? Brushes.Gold : Brushes.CornflowerBlue);
                break;
            case "loving": case "embarrassed": case "kissy": case "delicious":
                for (int j = 0; j < 2; j++)
                {
                    double f = (t + j*.5) % 1;
                    Symbol(heart, j == 0 ? 18 + 8*f : 163 - 9*f, 50 - 37*f,
                        Math.Sin(f*Math.PI)*1.25, j == 0 ? Brushes.HotPink : Brushes.LightCoral);
                }
                break;
            case "crying": case "sad":
                for (int j = 0; j < 2; j++)
                {
                    double f = (t + j*.5) % 1;
                    Symbol(drop, j == 0 ? 17 : 162, 18 + 38*f*f,
                        Math.Sin(f*Math.PI), Brushes.DeepSkyBlue);
                }
                break;
            case "angry":
                Symbol("M-1,-1 Q-1,-6 -5,-7 Q-6,-3 -1,-1 M1,-1 Q6,-1 7,-6 Q3,-5 1,-1 M1,1 Q1,6 6,7 Q5,3 1,1 M-1,1 Q-6,1 -7,6 Q-3,5 -1,1",
                       33, 35 - 5*pulse, 1 + pulse*.55, Brushes.OrangeRed);
                break;
            case "listening": case "speaking":
                for (int j = 0; j < 4; j++)
                {
                    double h = 3 + 11*Math.Pow(Math.Sin(2*Math.PI*t + j*1.15), 2);
                    dc.DrawRoundedRectangle(Brushes.CornflowerBlue, edge,
                        new Rect(142+6*j,24-h/2,5,h),2.5,2.5);
                }
                break;
            case "cool":
                if (k < 5) Symbol(star, 73+13*k, 103-4*k, .5+pulse, Brushes.White);
                break;
            case "cheering": case "greeting": case "laughing":
                for (int j = 0; j < 5; j++)
                {
                    double f = (t + j*.2) % 1;
                    Dot((j%2 == 0 ? 15 : 134) + j*6, 12+42*f*f, 2+Math.Sin(f*Math.PI),
                        j%3 == 0 ? Brushes.LightCoral : j%3 == 1 ? Brushes.Gold : Brushes.SkyBlue);
                }
                break;
            default:
                Symbol(star, 23, 38 - pulse*4, .25 + pulse, Brushes.Gold);
                Symbol(star, 154, 21 + pulse*5, 1.3 - pulse, Brushes.Gold);
                break;
        }
    }

    static byte[] Render(BitmapSource sprite, string name, int k, int count)
    {
        var scene = new DrawingVisual();
        RenderOptions.SetBitmapScalingMode(scene, BitmapScalingMode.Fant);
        using (var canvas = scene.RenderOpen())
        {
            canvas.DrawImage(sprite, new Rect(2, 2, 176, 176));
            Accent(canvas, name, k, count);
        }
        var image = new RenderTargetBitmap(Size, Size, 96, 96, PixelFormats.Pbgra32);
        image.Render(scene);
        // WIC chooses an adaptive palette. Reserve index 0 for GIF transparency.
        var colors = new BitmapPalette(image, 254).Colors.ToList();
        colors.Insert(0, Colors.Transparent);
        // Choose the nearest entry without WIC's error diffusion. LCD pixels are
        // individually visible, so spatial dithering would shimmer on a face.
        var pixels = new byte[Size * Size];
        var bgra = new byte[Size * Size * 4];
        new FormatConvertedBitmap(image, PixelFormats.Bgra32, null, 0).CopyPixels(bgra, Size*4, 0);
        var lookup = new Dictionary<int, byte>();
        for (int i = 0; i < pixels.Length; i++)
        {
            if (bgra[i*4+3] < 150) continue;
            int r = bgra[i*4+2], g = bgra[i*4+1], b = bgra[i*4];
            int key = (r << 16) | (g << 8) | b;
            if (!lookup.TryGetValue(key, out byte best))
            {
                int error = int.MaxValue;
                for (int j = 1; j < colors.Count; j++)
                {
                    int dr = r-colors[j].R, dg = g-colors[j].G, db = b-colors[j].B;
                    int distance = 3*dr*dr + 4*dg*dg + 2*db*db;
                    if (distance < error) { best = (byte)j; error = distance; }
                }
                lookup[key] = best;
            }
            pixels[i] = best;
        }
        var bitmap = BitmapSource.Create(Size,Size,96,96,PixelFormats.Indexed8,
            new BitmapPalette(colors),pixels,Size);
        var encoder = new GifBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));
        using var buffer = new MemoryStream();
        encoder.Save(buffer);
        return buffer.ToArray();
    }

    static void WriteAnimation(string file, List<(byte[] gif, int delay)> frames)
    {
        // WIC encodes each LZW stream. Keep a global table for the ESP32 decoder
        // and a local palette on later frames. Dispose to transparent between poses.
        using (var output = new BinaryWriter(new FileStream(file, FileMode.CreateNew)))
        {
            bool first = true;
            foreach (var (gif, delay) in frames)
            {
                int bits = gif[10] & 7;
                int table = (gif[10] & 128) != 0 ? 3 * (2 << bits) : 0;
                int desc = 13 + table;
                while (gif[desc] == 0x21)
                {
                    desc += 2;
                    while (gif[desc] != 0) desc += gif[desc]+1;
                    desc++;
                }
                if (gif[desc] != 0x2C || gif[^1] != 0x3B)
                    throw new InvalidDataException("Invalid WIC GIF block.");
                int palette = 13;
                if ((gif[desc+9] & 128) != 0)
                {
                    palette = desc + 10;
                    bits = gif[desc+9] & 7;
                    table = 3 * (2 << bits);
                }
                if (table == 0) throw new InvalidDataException("Palette required.");
                int data = desc+10+(palette == 13 ? 0 : table);
                if (first)
                {
                    output.Write(Encoding.ASCII.GetBytes("GIF89a"));
                    output.Write(gif,6,4);
                    output.Write((byte)(0xF0 | bits));
                    output.Write((ushort)0);
                    output.Write(gif,palette,table);
                    output.Write(new byte[]{0x21,0xFF,11});
                    output.Write(Encoding.ASCII.GetBytes("NETSCAPE2.0"));
                    output.Write(new byte[]{3,1,0,0,0});
                }
                output.Write(new byte[]{0x21,0xF9,4,9});
                output.Write((ushort)delay);
                output.Write((ushort)0);
                output.Write(gif,desc,9);
                output.Write((byte)((gif[desc+9]&64) | (first ? 0 : 128 | bits)));
                if (!first) output.Write(gif,palette,table);
                output.Write(gif,data,gif.Length-data-1);
                first = false;
            }
            output.Write((byte)0x3B);
        }
        using var stream = File.OpenRead(file);
        var decoded = new GifBitmapDecoder(stream, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
        if (decoded.Frames.Count != frames.Count) throw new InvalidDataException("Frame count");
        foreach (var frame in decoded.Frames)
        {
            var bitmap = new FormatConvertedBitmap(frame, PixelFormats.Bgra32, null, 0);
            var data = new byte[Size*Size*4];
            bitmap.CopyPixels(data,Size*4,0);
            if (frame.PixelWidth != Size || frame.PixelHeight != Size || data[3] != 0 ||
                data[(Size/2*Size+Size/2)*4+3] != 255)
                throw new InvalidDataException("Frame geometry or alpha");
        }
    }
}
