// ============================================================================
// 彼岸 · 桌面伴侣机器人 V2.0 (Bian Rover V2 - 5-DOF 方案 B)
// 文件: 02_torso_5dof.scad (胸腹 5-DOF 舵机集中动力躯干 + φ8mm支撑臂锁座)
// 单位: 毫米 (mm) | 适配舵机: GH-S37D (3.7g) × 3 + PDI-6204MG (4.3g) × 2
// ============================================================================

$fn = 64;

// GH-S37D 超微舵机仓尺寸 (含 +0.2mm 公差)
s37_l = 20.2;
s37_w = 8.7;
s37_h = 17.5;

// 4.3g 金属齿舵机仓尺寸 (骨盆腿部驱动)
s43_l = 20.4;
s43_w = 9.2;
s43_h = 19.5;

// 背后航空铝合金支撑杆插孔
rod_d = 8.2; // φ8mm 金属空心管 +0.2mm 紧配公差

module TorsoChassisV2() {
    difference() {
        union() {
            // 上胸腔流线机甲外壳
            hull() {
                translate([0, 0, 16]) cube([46, 32, 26], center=true);
                translate([0, 0, -4]) cube([36, 26, 16], center=true);
            }
            // 下骨盆髋关节外壳
            translate([0, 0, -18])
                cube([42, 28, 18], center=true);

            // 背部 φ8mm 金属支撑臂安装凸台
            translate([0, -17, -6])
                rotate([15, 0, 0])
                cylinder(d=16, h=22, center=true);
        }

        // 内部主空腔 (轻量化减重 + 线束汇聚空间)
        translate([0, 2, 4])
            cube([36, 22, 34], center=true);

        // 【舵机 1】颈部转头舵机 (GH-S37D，垂直向上)
        translate([0, 2, 22])
            cube([s37_l, s37_w, s37_h], center=true);

        // 【舵机 2 & 3】左右肩部挥手/托腮舵机 (GH-S37D，轴线沿 X 轴向外伸出)
        for (side = [-1, 1]) {
            translate([side * 16, 2, 12])
                cube([s37_h, s37_l, s37_w], center=true);
            // 舵机轴输出孔
            translate([side * 24, 2, 12])
                rotate([0, 90, 0])
                cylinder(d=8.5, h=6, center=true);
        }

        // 【舵机 4 & 5】骨盆左右髋关节舵机 (4.3g 金属齿，轴线沿 X 轴向外伸出)
        for (side = [-1, 1]) {
            translate([side * 11, 0, -18])
                cube([s43_h, s43_l, s43_w], center=true);
            // 髋关节轴输出孔
            translate([side * 22, 0, -18])
                rotate([0, 90, 0])
                cylinder(d=9.5, h=8, center=true);
        }

        // 背部 φ8mm 金属支撑杆插槽与穿线直通孔
        translate([0, -17, -6])
            rotate([15, 0, 0])
            cylinder(d=rod_d, h=28, center=true);
        // 内部过线连通窗口 (从支撑杆管口直通胸腔内部)
        translate([0, -10, -2])
            cube([10, 14, 14], center=true);
        // M3 顶丝锁紧孔 (从背面拧入固定金属杆)
        translate([0, -26, -6])
            rotate([90, 0, 0])
            cylinder(d=2.6, h=12, center=true);
    }

    // 胸口能量核装饰窗 (可贴透明树脂片 + 1颗 WS2812 LED)
    translate([0, 16.5, 10])
        rotate([90, 0, 0])
        difference() {
            cylinder(d=14, h=2, center=true);
            cylinder(d=9, h=3, center=true);
        }
}

TorsoChassisV2();
