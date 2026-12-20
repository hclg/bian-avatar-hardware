// ============================================================================
// 彼岸 · 桌面伴侣机器人 V2.0 (Bian Rover V2 - 5-DOF 方案 B)
// 文件: bian_rover_v2_assembly.scad (全机总装预览与一键分件导出入口)
// 用法: 在 OpenSCAD 中修改 part_to_export 变量即可导出对应零件 STL
// ============================================================================

include <01_head_and_bezel.scad>
include <02_torso_5dof.scad>
include <03_limbs_armor.scad>
include <04_chassis_3tier.scad>

// 导出控制开关: "assembly" | "head" | "bezel" | "ears" | "torso" | "arms" | "legs" | "chassis_low" | "chassis_mid" | "chassis_top"
part_to_export = "assembly";

module AluminumBoomRod() {
    color([0.75, 0.78, 0.82])
    union() {
        // 垂直下段插入底座后部
        translate([0, -44, 52]) cylinder(d=8, h=80, center=true);
        // 向前弯折支撑人偶背部
        translate([0, -30, 102]) rotate([45, 0, 0]) cylinder(d=8, h=42, center=true);
    }
}

if (part_to_export == "assembly") {
    // 1. 三层悬浮移动底座 (贴地 Z=16，32mm 宽松免焊接版)
    translate([0, 0, 16]) {
        LowerChassisV2();
        color([0.22, 0.28, 0.36]) translate([0, 0, 19]) MiddleArmorRingV2();
        color([0.94, 0.96, 0.99]) translate([0, 0, 26]) UpperPlatformV2();
    }

    // 2. φ8mm 航空铝合金空心弯管支撑臂
    AluminumBoomRod();

    // 3. 空中跃动姿态机甲人偶 (悬空于底盘上方 Z=122)
    translate([0, 2, 122]) {
        // 胸腹 5-DOF 主体
        color([0.94, 0.96, 0.99]) TorsoChassisV2();

        // 头部 (留出清晰颈部空间 Z=69)
        translate([0, 0, 69]) rotate([0, 0, 8]) {
            color([0.94, 0.96, 0.99]) HeadShellV2();
            color([0.12, 0.14, 0.18]) FaceBezelV2();
            color([0.3, 0.85, 1.0, 0.8]) CatEarDiffusers();
        }

        // 右臂 (外展挥手打招呼上扬姿态)
        translate([28, 2, 14]) rotate([-110, 0, 25])
            color([0.94, 0.96, 0.99]) RightArmV2();

        // 左臂 (微外展)
        translate([-28, 2, 14]) rotate([-20, 0, -10])
            color([0.94, 0.96, 0.99]) LeftArmV2();

        // 双腿 (腾空奔跑跃动姿态)
        translate([16, 0, -18]) rotate([-15, 0, 4])
            color([0.94, 0.96, 0.99]) LegArmorV2(1);
        translate([-16, 0, -18]) rotate([22, 0, -4])
            color([0.94, 0.96, 0.99]) LegArmorV2(-1);
    }
}
