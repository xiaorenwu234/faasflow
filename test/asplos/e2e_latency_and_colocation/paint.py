from matplotlib.markers import MarkerStyle
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from matplotlib.pyplot import MultipleLocator


# 数据准备
configs = [
    'container',
    'wasm(general)',
    'wasm(shared memory)',
]

workloads = ['cycles', 'epigenomics', 'genome', 'soykb']
tick_label = ["Cyc", "Epi", "Gen", "Soy"]  # 缩写标签，与参考图保持一致

# 性能数据（三种配置在四个工作负载上的值）
data = [
    [289.07592010498047, 168.10053968429565, 182.58627271652222, 361.61206436157227],  # container
    [100.02274060249329, 152.15747332572937, 183.43280911445618, 260.6715466976166],    # wasm(argv,stdout)
    [54.970962047576904, 58.72189378738403, 31.568518340587616, 55.22995948791504]   # wasm(共享内存)
]

# 计算相对性能提升（以container为基准，值越大性能越好）
upgradation = [
    [1-data[1][i]/data[0][i] for i in range(len(workloads))],  # wasm(argv,stdout)相对container
    [1-data[2][i]/data[0][i] for i in range(len(workloads))],  # wasm(共享内存)相对container
]

# 创建图形
fig = plt.figure(figsize=(15, 7))
gs = gridspec.GridSpec(1, 2, width_ratios=[6, 1]) 
ax1 = fig.add_subplot(gs[0])   # 主坐标轴（柱状图）

# 设置字体大小
plt.rcParams.update({'font.size': 28})

# 柱状图参数
x = np.arange(len(workloads))
bar_width = 0.20

# 绘制柱状图（使用参考代码中的颜色方案）
ax1.bar(x-0.5*bar_width, data[0], bar_width, color="#76180E", 
        align="center", label=configs[0], edgecolor='black', linewidth=2)
ax1.bar(x+0.5*bar_width, data[1], bar_width, color="#C46025", 
        align="center", label=configs[1], edgecolor='black', linewidth=2)
ax1.bar(x+1.5*bar_width, data[2], bar_width, color="#F0AC48", 
        align="center", label=configs[2], edgecolor='black', linewidth=2)

# 设置主坐标轴（Y1）属性
max_value = max([max(d) for d in data])
ax1.set_ylim(0, max_value * 1.25)  # 设置Y轴上限
ax1.tick_params(labelsize=15)
ax1.set_xticklabels(tick_label, fontsize=15)
ax1.set_ylabel('The End-To-End Latencies', fontsize=20)
plt.xticks(x + 0.5*bar_width, tick_label, rotation=0)  # 调整X轴标签位置

# 添加水平参考线
y_ticks = np.arange(0, int(max_value * 1.2) + 1, 50)
for y_t in y_ticks:
    if y_t != 0:
        ax1.axhline(y=y_t, color='tab:grey', linestyle='--')

# 设置Y轴刻度间隔
y1_major_locator = MultipleLocator(50)
ax1.yaxis.set_major_locator(y1_major_locator)

# 添加图例
ax1.legend(ncol=1, loc='upper left', fontsize=18, handlelength=1.7)

# 创建双Y轴（用于退化折线图）
ax2 = ax1.twinx()

# 绘制退化折线图
ax2.plot(x+0.5*bar_width, upgradation[0], color="#C46025", linewidth=3,
         label=f'{configs[1]}', marker='o', ms=12)
ax2.plot(x+0.5*bar_width, upgradation[1], color="#D39943", linewidth=3,
         label=f'{configs[2]}', marker='o', ms=12)

# 手动设置右侧Y轴范围和刻度，将折线图上移
ax2.set_ylim(-1.3, 1.3)  # 扩大Y轴范围，让折线图集中在上半部分
ax2.set_yticks(np.arange(-1.2, 1.3, 0.3))  # 自定义不均匀刻度
ax2.set_ylabel('Performance Upgradation', fontsize=20)
ax2.legend(ncol=1, loc='upper right', fontsize=18, handlelength=1.7)
ax2.tick_params(labelsize=15)

# 调整布局并保存
plt.tight_layout(pad=0)
fig.savefig("performance_comparison.pdf", bbox_inches='tight')
plt.show()
    