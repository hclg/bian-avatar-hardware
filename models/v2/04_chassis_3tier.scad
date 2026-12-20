// ============================================================================
// 彼岸 · 桌面伴侣机器人 V2.0 (Bian Rover V2 - 5-DOF 方案 B)
// 文件: 04_chassis_3tier.scad (32mm 宽松免焊移动底盘: 动力仓 + 装甲中框 + 旋转平台)
// 单位: 毫米 (mm) | 适配: 原装 ESP32-S3-DevKitC-1 + 杜邦线 + 18650 + VL53L0X防撞
// ============================================================================

$fn = 80;

base_l = 128; // 底盘长度
base_w = 112; // 底盘宽度

// 1. 下层: 32mm 宽松动力与控制仓 (直接平放 DevKitC-1 + 杜邦线不顶盖)
module LowerChassisV2() {
    difference() {
        union() {
            // 流线型圆角矩形底座 (高度加高至 32mm)
            hull() {
                for (dx = [-44, 44], dy = [-36, 36])
                    translate([dx, dy, 0])
                        cylinder(d=36, h=32, center=true);
            }
            // 前后轮眉护甲
            for (side = [-1, 1])
                translate([side * 48, 0, -2])
                    cube([16, 46, 22], center=true);
        }

        // 内部主仓挖空 (96 × 80 × 28mm，轻松容纳 DevKitC-1 + 杜邦线 + 18650 + PCA9685)
        translate([0, 0, 4])
            hull() {
                for (dx = [-36, 36], dy = [-28, 28])
                    translate([dx, dy, 0])
                        cylinder(d=24, h=28, center=true);
            }

        // 底部 80g 配重铁块内嵌槽 (55×40×6mm)
        translate([0, 0, -13])
            cube([56, 42, 6], center=true);

        // 左右 N20 金属减速电机卡槽 (12.2 × 10.2 × 26mm)
        for (side = [-1, 1]) {
            translate([side * 38, 0, -5])
                cube([28, 12.5, 10.5], center=true);
            // 轮轴出孔 (φ5mm)
            translate([side * 54, 0, -5])
                rotate([0, 90, 0])
                cylinder(d=6, h=12, center=true);
            // 32mm 静音硅胶轮避让槽
            translate([side * 56, 0, -6])
                cube([14, 38, 22], center=true);
        }

        // 前后 2 个 10mm 万向牛眼轮沉孔
        for (dy = [-42, 42])
            translate([0, dy, -14])
                cylinder(d=14, h=8, center=true);

        // 3 路 TCRT5000 防跌落红外探头开孔 (左前 / 右前 / 正后)
        translate([-28, 44, -13]) cube([12, 10, 10], center=true);
        translate([28, 44, -13]) cube([12, 10, 10], center=true);
        translate([0, -46, -13]) cube([12, 10, 10], center=true);

        // 前脸居中: VL53L0X ToF 激光防撞避障窗口 (18 × 10 mm)
        translate([0, 56, 2])
            cube([18, 12, 10], center=true);

        // 尾部右侧: ESP32-S3 Type-C 烧录/充电直通口
        translate([18, -56, 2])
            cube([12, 14, 8], center=true);
    }
}

// 2. 中层: 机甲腰线装饰中框 (简洁机甲灰/黑色树脂，无需灯带)
module MiddleArmorRingV2() {
    difference() {
        hull() {
            for (dx = [-42, 42], dy = [-34, 34])
                translate([dx, dy, 0])
                    cylinder(d=34, h=6, center=true);
        }
        hull() {
            for (dx = [-38, 38], dy = [-30, 30])
                translate([dx, dy, 0])
                    cylinder(d=26, h=8, center=true);
        }
    }
}

// 3. 上层: 360° 可调旋转平台 + 支撑臂锁紧座 + 磁吸拓展接口
module UpperPlatformV2() {
    difference() {
        union() {
            hull() {
                for (dx = [-38, 38], dy = [-30, 30])
                    translate([dx, dy, 0])
                        cylinder(d=32, h=8, center=true);
            }
            // 后置 φ8mm 航空铝支撑杆基座凸台 (后移至 Y=-44 避开腿部)
            translate([0, -44, 10])
                cylinder(d=20, h=16, center=true);
        }

        // 支撑杆中心垂直插孔 (φ8.2mm) + 内部过线直通孔
        translate([0, -44, 6])
            cylinder(d=8.2, h=28, center=true);

        // 支撑杆锁紧 M3 顶丝孔
        translate([0, -54, 12])
            rotate([90, 0, 0])
            cylinder(d=2.6, h=12, center=true);

        // 平台表面 4 个磁吸拓展附件磁铁孔 (φ5.2 × 2.2mm)
        for (dx = [-18, 18], dy = [-6, 22])
            translate([dx, dy, 3])
                cylinder(d=5.2, h=3, center=true);
    }
}

// 叠层装配预览
LowerChassisV2();
color([0.2, 0.25, 0.32]) translate([0, 0, 19]) MiddleArmorRingV2();
color([0.92, 0.94, 0.97]) translate([0, 0, 26]) UpperPlatformV2();
