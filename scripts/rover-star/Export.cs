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
    static readonly string[] Names = {
        "neutral", "relaxed", "sleepy", "happy", "laughing", "winking",
        "loving", "embarrassed", "thinking", "surprised", "crying", "angry"
    };

    [STAThread]
    static void Main(string[] args)
    {
        if (args.Length != 2 || Directory.Exists(args[1]))
            throw new ArgumentException("Expected atlas.png and a new output directory.");
        using var input = File.OpenRead(args[0]);
        var source = new PngBitmapDecoder(input, BitmapCreateOptions.None, BitmapCacheOption.OnLoad).Frames[0];
        if (source.PixelWidth != 1448 || source.PixelHeight != 1086)
            throw new InvalidDataException("Expected the 4 x 3 Star atlas.");
        Directory.CreateDirectory(args[1]);
        for (int i = 0; i < Names.Length; i++)
        {
            var frames = new List<(byte[] gif, int delay)>();
            for (int phase = 0; phase < 4; phase++)
            {
                int pose = (i, phase) switch {
                    (0, 3) => 1, (3, 2) => 4, (4, 3) => 3, (5, 3) => 0, _ => i
                };
                int delay = i switch {
                    0 => phase == 3 ? 12 : 88,
                    3 or 4 => phase == 2 ? 28 : 45,
                    5 => phase == 3 ? 95 : 20,
                    2 => 65, _ => 36
                };
                frames.Add((Render(source, pose, i, phase), delay));
            }
            WriteAnimation(Path.Combine(args[1], Names[i]+".gif"), frames);
        }
        Console.WriteLine("Verified 12 animations, 48 frames, 180 x 180");
    }

    static byte[] Render(BitmapSource atlas, int pose, int state, int phase)
    {
        var sprite = new CroppedBitmap(atlas, new Int32Rect(pose % 4 * 362, pose / 4 * 362, 362, 362));
        var scene = new DrawingVisual();
        RenderOptions.SetBitmapScalingMode(scene, BitmapScalingMode.Fant);
        using (var canvas = scene.RenderOpen())
        {
            canvas.DrawImage(sprite, new Rect(2, 2, 176, 176));
            if (state == 8 || state == 2)
            {
                // Three small thought bubbles, independently timed.
                for (var k = 0; k < 3; k++)
                {
                    double r = phase == k ? 4 : 2.4;
                    canvas.DrawEllipse(phase == k ? Brushes.Gold : Brushes.LightSkyBlue,
                        new Pen(Brushes.White, 1), new Point(134 + 13*k, 24 - 5*k), r, r);
                }
            }
            else
            {
                var tint = state switch {
                    10 => Brushes.DeepSkyBlue, 11 => Brushes.OrangeRed,
                    6 or 7 => Brushes.HotPink, _ => Brushes.Gold
                };
                for (int k = 0; k < 2; k++)
                {
                    double r = new double[]{3,6,4,1}[(phase + 2*k)%4];
                    double x = k == 0 ? 23 : 153, y = k == 0 ? 39 : 23;
                    var shape = new StreamGeometry();
                    using (var path = shape.Open())
                    {
                        path.BeginFigure(new Point(x, y-r), true, true);
                        foreach (var (u,v) in new (double,double)[]{(.25,-.25),(1,0),(.25,.25),
                                     (0,1),(-.25,.25),(-1,0),(-.25,-.25)})
                            path.LineTo(new Point(x+u*r,y+v*r), true, false);
                    }
                    canvas.DrawGeometry(tint, new Pen(Brushes.White, 1), shape);
                }
            }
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
