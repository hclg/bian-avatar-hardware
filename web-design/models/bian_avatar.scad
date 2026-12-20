// 彼岸 · 赋身实体 (Avatar Genesis) 3D 打印外壳模型源码
// 格式: OpenSCAD 脚本 (可直接在 OpenSCAD 渲染并导出 STL)
// 适配嘉立创三维猴 / 拓竹 3D 打印机 (推荐材料: 白色 PETG 或 8000 树脂)

$fn = 100;

// ====== 全局尺寸规约 (毫米 mm) ======
head_width = 82;      // 头部宽度
head_depth = 76;      // 头部进深
head_height = 86;     // 头部高度
wall_thick = 1.8;     // 壳体壁厚 (高刚度抗摔)

screen_w = 32.0;      // 1.69寸屏幕开孔宽
screen_h = 36.5;      // 1.69寸屏幕开孔高
screen_r = 4.0;       // 屏幕圆角

camera_d = 8.5;       // 额头 OV2640 镜头孔径
laser_d = 6.2;        // 下巴激光逗猫管孔径 (向下倾斜 15 度)

// ====== 1. 头盖上壳 (含 TTP223 触摸感应内槽与后散热孔) ======
module HeadShell() {
    difference() {
        // 水滴蛋形外轮廓
        scale([head_width/2, head_depth/2, head_height/2])
            sphere(r=1);
            
        // 内部掏空
        scale([(head_width - wall_thick*2)/2, (head_depth - wall_thick*2)/2, (head_height - wall_thick*2)/2])
            sphere(r=1);
            
        // 屏幕与前框切口 (前倾 12 度黄金仰角)
        translate([0, head_depth/4, 0])
            rotate([-12, 0, 0])
            cube([screen_w + 12, head_depth, screen_h + 16], center=true);
            
        // 颈部舵机安装下开孔
        translate([0, 0, -head_height/2 + 2])
            cylinder(d=38, h=10, center=true);
            
        // 背部微型百叶窗散热槽
        for(i = [-2 : 2]) {
            translate([0, -head_depth/2 + 2, i * 4])
                cube([26, 6, 1.6], center=true);
        }
    }
    
    // 头顶内壁 TTP223 电容触摸卡槽 (免螺丝无损紧贴外壳)
    translate([0, 0, head_height/2 - 5])
        difference() {
            cube([16, 14, 5], center=true);
            cube([12.5, 11.5, 6], center=true);
        }
}

// ====== 2. 黑晶微弧前框 (固定屏幕、摄像头与激光) ======
module ScreenBezel() {
    difference() {
        // 前面板基座
        rotate([-12, 0, 0])
        translate([0, head_depth/3, 0])
            cube([screen_w + 10, 4, screen_h + 14], center=true);
            
        // 屏幕中心视口
        rotate([-12, 0, 0])
        translate([0, head_depth/3, -2])
            cube([screen_w, 10, screen_h], center=true);
            
        // 额头摄像头孔
        rotate([-12, 0, 0])
        translate([0, head_depth/3, screen_h/2 + 3])
            rotate([90, 0, 0])
            cylinder(d=camera_d, h=10, center=true);
            
        // 下巴斜下激光孔 (向下 25° 倾斜投射至桌面)
        rotate([-12 + 25, 0, 0])
        translate([0, head_depth/3 - 2, -screen_h/2 - 4])
            rotate([90, 0, 0])
            cylinder(d=laser_d, h=12, center=true);
    }
}

// ====== 3. 双轴舵机颈椎骨架 (MG90S 专用) ======
module NeckGimbal() {
    difference() {
        cylinder(d=36, h=18, center=true);
        // MG90S 舵机卡槽 (23 x 12.5 mm)
        cube([23.2, 12.8, 20], center=true);
        // 内部穿线通道 (避免舵机旋转拉扯杜邦线)
        cylinder(d=10, h=25, center=true);
    }
}

// ====== 4. 低重心防推翻底座 (预留 90g 配重舱 + 4个吸盘位) ======
module BaseHeavy() {
    difference() {
        // 圆台稳固外壳
        cylinder(d1=88, d2=65, h=22, center=true);
        
        // 内部 90g 铸铁/配重块安装仓
        translate([0, 0, -3])
            cylinder(d=58, h=14, center=true);
            
        // WS2812 导光圈安装槽 (外径 45mm, 内径 35mm)
        translate([0, 0, 9])
            difference() {
                cylinder(d=48, h=4, center=true);
                cylinder(d=32, h=5, center=true);
            }
            
        // 底部 4 个硅胶吸盘脚垫沉孔 (均布 90°)
        for(a = [0, 90, 180, 270]) {
            rotate([0, 0, a])
            translate([36, 0, -10])
                cylinder(d=12, h=4, center=true);
        }
        
        // 后置 Type-C 供电开孔
        translate([0, -40, 2])
            cube([10, 15, 6], center=true);
    }
}

// 默认总装呈现
HeadShell();
ScreenBezel();
translate([0, 0, -45]) NeckGimbal();
translate([0, 0, -70]) BaseHeavy();
