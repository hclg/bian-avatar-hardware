// ============================================================================
// 彼岸 · 桌面伴侣机器人 V2.0 (Bian Rover V2 - 5-DOF 方案 B)
// 文件: 01_head_and_bezel.scad (猫耳流线头舱 + 声学耳罩 + 黑晶前框)
// 单位: 毫米 (mm) | 适配工艺: SLA 光敏树脂 (8000白/哑光黑) 或 FDM PETG
// ============================================================================

$fn = 80;

// --- 核心尺寸与装配公差 (mm) ---
head_w = 84.0;
head_d = 76.0;
head_h = 72.0;
wall_t = 1.8;

// 1.69寸 ST7789V 屏幕模组 (含 +0.25mm 玻璃防碎公差)
scr_w = 32.2;
scr_h = 36.8;
scr_tilt = -12; // 12度黄金仰角

// 传感器与声学孔位
cam_d = 8.6;    // OV2640 广角镜头孔
ir_d = 5.2;     // 红外发射管开孔 (全屋无死角遥控空调/电视)
mic_d = 4.0;    // INMP441 拾音孔阵列中心
spk_d = 28.2;   // 28mm 超薄腔体喇叭卡槽

// 模块 1: 猫耳头舱外壳
module HeadShellV2() {
    difference() {
        union() {
            // 主头盔胶囊壳体 (略扁宽萌系比例)
            scale([head_w/2, head_d/2, head_h/2])
                sphere(r=1);

            // 左右对称立体声学耳罩 (左麦右扬声器)
            for (side = [-1, 1]) {
                translate([side * (head_w/2 - 2), 0, -2])
                    rotate([0, 90, 0])
                    cylinder(d=34, h=8, center=true);
                // 耳罩外环装饰凸台
                translate([side * (head_w/2 + 2), 0, -2])
                    rotate([0, 90, 0])
                    cylinder(d=26, h=4, center=true);
            }

            // 头顶双猫耳外壳 (左右各一，内带导光镂空)
            for (side = [-1, 1]) {
                translate([side * 24, -2, head_h/2 - 6])
                    rotate([8, side * -18, 0])
                    hull() {
                        cylinder(d=20, h=2);
                        translate([0, 0, 18]) sphere(d=6);
                    }
            }
        }

        // 内部掏空 (保持 1.8mm 壁厚)
        scale([(head_w - wall_t*2)/2, (head_d - wall_t*2)/2, (head_h - wall_t*2)/2])
            sphere(r=1);

        // 猫耳内部导光镂空槽 (供透明树脂猫耳内芯与 LED 嵌入)
        for (side = [-1, 1]) {
            translate([side * 24, 0, head_h/2 - 4])
                rotate([8, side * -18, 0])
                hull() {
                    cylinder(d=12, h=4);
                    translate([0, 0, 14]) sphere(d=3);
                }
        }

        // 前脸深邃帽檐凹槽 (向内退让 4mm 形成宇航遮光帽檐)
        rotate([scr_tilt, 0, 0])
        translate([0, head_d/2 - 6, 0])
            cube([56, 20, 50], center=true);

        // 左侧耳罩: INMP441 蜂窝拾音孔
        translate([-head_w/2 - 2, 0, -2])
            for (dz = [-5, 0, 5], dy = [-5, 0, 5])
                translate([0, dy, dz])
                    rotate([0, 90, 0])
                    cylinder(d=1.6, h=12, center=true);

        // 右侧耳罩: 28mm 扬声器出音槽
        translate([head_w/2 + 2, 0, -2])
            for (dz = [-6, -2, 2, 6])
                translate([0, 0, dz])
                    cube([12, 16, 1.8], center=true);

        // 底部颈部舵机轴孔 (连接胸腔 GH-S37D 舵盘 + 过线孔)
        translate([0, 0, -head_h/2 + 2])
            cylinder(d=28, h=12, center=true);
    }

    // 头顶内壁 TTP223 摸头电容传感器卡槽 (免螺丝紧贴)
    translate([0, 0, head_h/2 - 4.5])
        difference() {
            cube([16, 14, 4], center=true);
            cube([12.5, 11.5, 5], center=true);
        }

    // 颈部底部舵盘固定柱 (适配 GH-S37D 十字舵盘，M2自攻锁紧)
    translate([0, 0, -head_h/2 + 8])
        difference() {
            cylinder(d=24, h=4, center=true);
            cylinder(d=8, h=6, center=true); // 中心穿线孔
        }

    // 额头内壁 XIAO ESP32S3 Sense 邮票视觉小板卡槽 (21.4 × 17.9 mm)
    translate([0, head_d/2 - 17, 16])
        difference() {
            cube([25, 4, 21.5], center=true);
            cube([21.4, 5, 17.9], center=true);
        }
}

// 模块 2: 黑晶微弧内嵌前框 (黑色哑光树脂打印)
module FaceBezelV2() {
    difference() {
        rotate([scr_tilt, 0, 0])
        translate([0, head_d/2 - 11, 0])
            cube([54, 4.5, 48], center=true);

        // 1.69寸屏幕视口
        rotate([scr_tilt, 0, 0])
        translate([0, head_d/2 - 11, -1.5])
            cube([scr_w, 10, scr_h], center=true);

        // 额头 OV2640 摄像头孔
        rotate([scr_tilt, 0, 0])
        translate([0, head_d/2 - 11, scr_h/2 + 3.5])
            rotate([90, 0, 0])
            cylinder(d=cam_d, h=10, center=true);

        // 额头右侧 红外遥控发射管孔 (5mm IR LED，高处无遮挡)
        rotate([scr_tilt, 0, 0])
        translate([12, head_d/2 - 11, scr_h/2 + 3.5])
            rotate([90, 0, 0])
            cylinder(d=ir_d, h=10, center=true);
    }
}

// 模块 3: 导光猫耳内芯 (半透明磨砂树脂打印 × 2)
module CatEarDiffusers() {
    for (side = [-1, 1]) {
        translate([side * 24, 0, head_h/2 - 4])
            rotate([8, side * -18, 0])
            hull() {
                cylinder(d=11.4, h=3.5);
                translate([0, 0, 13.5]) sphere(d=2.6);
            }
    }
}

// 默认渲染预览
HeadShellV2();
color([0.15, 0.17, 0.22]) FaceBezelV2();
color([0.4, 0.85, 1.0, 0.7]) CatEarDiffusers();
