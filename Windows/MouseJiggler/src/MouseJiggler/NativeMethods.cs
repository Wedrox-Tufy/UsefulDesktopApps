using System.Runtime.InteropServices;

namespace MouseJiggler;

/// <summary>Kullanılan birkaç Windows API çağrısı.</summary>
internal static class NativeMethods
{
    public const uint InputMouse = 0;
    public const uint MouseEventFMove = 0x0001;

    public const uint EsContinuous = 0x80000000;
    public const uint EsSystemRequired = 0x00000001;
    public const uint EsDisplayRequired = 0x00000002;

    [StructLayout(LayoutKind.Sequential)]
    public struct MOUSEINPUT
    {
        public int dx;
        public int dy;
        public uint mouseData;
        public uint dwFlags;
        public uint time;
        public nint dwExtraInfo;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct KEYBDINPUT
    {
        public ushort wVk;
        public ushort wScan;
        public uint dwFlags;
        public uint time;
        public nint dwExtraInfo;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct HARDWAREINPUT
    {
        public uint uMsg;
        public ushort wParamL;
        public ushort wParamH;
    }

    /// <summary>INPUT içindeki birleşim; boyutu en büyük üyeye (MOUSEINPUT) göre belirlenir.</summary>
    [StructLayout(LayoutKind.Explicit)]
    public struct InputUnion
    {
        [FieldOffset(0)] public MOUSEINPUT mi;
        [FieldOffset(0)] public KEYBDINPUT ki;
        [FieldOffset(0)] public HARDWAREINPUT hi;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct INPUT
    {
        public uint type;
        public InputUnion u;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct LASTINPUTINFO
    {
        public uint cbSize;
        public uint dwTime;
    }

    [DllImport("user32.dll", SetLastError = true)]
    public static extern uint SendInput(uint nInputs, [In] INPUT[] pInputs, int cbSize);

    [DllImport("user32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool GetLastInputInfo(ref LASTINPUTINFO plii);

    [DllImport("kernel32.dll")]
    public static extern uint GetTickCount();

    [DllImport("kernel32.dll")]
    public static extern uint SetThreadExecutionState(uint esFlags);

    [DllImport("user32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool DestroyIcon(nint hIcon);

    /// <summary>Son klavye/fare hareketinden bu yana geçen süre (saniye).</summary>
    public static double IdleSeconds()
    {
        var info = new LASTINPUTINFO { cbSize = (uint)Marshal.SizeOf<LASTINPUTINFO>() };
        if (!GetLastInputInfo(ref info))
        {
            return 0;
        }
        // GetTickCount ~49 günde bir başa sarar; fark 32 bit içinde (taşarak) hesaplanır.
        var elapsedMs = unchecked(GetTickCount() - info.dwTime);
        return elapsedMs / 1000.0;
    }

    /// <summary>Fareyi 1 piksel sağa, sonra geri oynatır. Gözle fark edilmez ama Windows bunu hareket sayar.</summary>
    public static void Jiggle()
    {
        var inputs = new INPUT[2];
        for (var i = 0; i < 2; i++)
        {
            inputs[i].type = InputMouse;
            inputs[i].u.mi = new MOUSEINPUT { dx = i == 0 ? 1 : -1, dwFlags = MouseEventFMove };
        }
        SendInput((uint)inputs.Length, inputs, Marshal.SizeOf<INPUT>());
    }

    /// <summary>
    /// Ekranın kapanmasını ve uykuyu engeller ya da serbest bırakır. Bu istek çağıran iş parçacığına bağlıdır;
    /// hep aynı iş parçacığından çağrılmalı.
    /// </summary>
    public static void SetKeepAwake(bool enabled) =>
        SetThreadExecutionState(enabled ? EsContinuous | EsSystemRequired | EsDisplayRequired : EsContinuous);
}
