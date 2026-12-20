// ============================================================================
// 彼岸 · 桌面伴侣机器人 V2.0 (Bian Rover V2 - 5-DOF 方案 B)
// 文件: 03_limbs_armor.scad (左右机甲手臂 + 左右折叠腿部护甲)
// 单位: 毫米 (mm) | 特点: 轻量中空薄壁，直接卡合胸腹舵盘输出轴
// ============================================================================

$fn = 64;

// 通用舵盘卡槽 (适配 3.7g/4.3g 舵机一字臂)
module ServoHornSlot() {
    hull() {
        cylinder(d=5.5, h=3, center=true);
        translate([8, 0, 0]) cylinder(d=3.2, h=3, center=true);
    }
    cylinder(d=2.2, h=10, center=true); // 中心固定螺丝孔
}

// 机甲右臂 (挥手打招呼造型，前臂微扬)
module RightArmV2() {
    difference() {
        union() {
            // 肩甲圆球
            sphere(d=15);
            // 上臂连杆
            translate([2, 0, -13]) cylinder(d1=10, d2=12, h=22, center=true);
            // 肘关节球
            translate([2, 0, -24]) sphere(d=10);
            // 前臂微曲外扬 (配合抬臂挥手)
            translate([2, 6, -32])
                rotate([-40, 0, 0])
                cylinder(d1=12, d2=10, h=18, center=true);
            // 萌系机甲手掌
            translate([2, 12, -39])
                scale([1, 0.7, 1.2])
                sphere(d=11);
        }
        // 内侧舵盘固定凹槽
        translate([-5.5, 0, 0])
            rotate([0, 90, 0])
            ServoHornSlot();
    }
}

// 机甲左臂 (微曲向内收拢，配合抬臂实现“思考摸下巴”动作)
module LeftArmV2() {
    difference() {
        union() {
            sphere(d=15);
            translate([-2, 0, -13]) cylinder(d1=10, d2=12, h=22, center=true);
            translate([-2, 0, -24]) sphere(d=10);
            // 前臂向内收拢 25° 指向下巴方位
            translate([2, 6, -31])
                rotate([-45, 0, 22])
                cylinder(d1=12, d2=10, h=18, center=true);
            translate([5, 11, -38])
                scale([1, 0.7, 1.2])
                sphere(d=11);
        }
        translate([5.5, 0, 0])
            rotate([0, -90, 0])
            ServoHornSlot();
    }
}

// 机甲腿部 (单侧，镜像打印即可得到左右腿，支持坐姿前伸与跃动后曲)
module LegArmorV2(side=1) {
    difference() {
        union() {
            // 髋关节球包
            sphere(d=16);
            // 机甲大腿
            translate([0, 2, -14])
                rotate([-12, 0, 0])
                cube([13, 14, 24], center=true);
            // 护膝装甲
            translate([0, 7, -25])
                sphere(d=13);
            // 小腿 (向后微曲 30°，呈现腾空跃动感)
            translate([0, -2, -35])
                rotate([32, 0, 0])
                cube([12, 13, 22], center=true);
            // 机甲脚掌
            translate([0, -5, -45])
                rotate([15, 0, 0])
                cube([14, 20, 8], center=true);
        }
        // 内侧舵盘卡槽
        translate([-side * 6, 0, 0])
            rotate([0, side * 90, 0])
            ServoHornSlot();
    }
}

// 排版预览 (分开摆放以便切片)
translate([35, 0, 0]) RightArmV2();
translate([-35, 0, 0]) LeftArmV2();
translate([15, -40, 0]) LegArmorV2(1);
translate([-15, -40, 0]) LegArmorV2(-1);
