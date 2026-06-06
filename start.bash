#!/bin/bash

# FaaSFlow 系统启动脚本
# 根据不同的模式启动系统组件

MASTER_IP="192.168.103.110"

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

print_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 显示使用说明
show_usage() {
    echo "FaaSFlow 系统启动脚本"
    echo ""
    echo "用法: $0 [选项]"
    echo ""
    echo "选项:"
    echo "  --mode=MODE          系统模式 (WorkerSP 或 MasterSP)"
    echo "  --component=COMP     启动组件 (gateway, proxy, master-proxy)"
    echo "  --ip=IP             指定当前服务器IP"
    echo "  --stop              停止所有FaaSFlow进程"
    echo "  --status            查看系统状态"
    echo "  --help              显示此帮助信息"
    echo ""
    echo "示例:"
    echo "  $0 --mode=WorkerSP --component=gateway --ip=192.168.103.110"
    echo "  $0 --mode=WorkerSP --component=proxy --ip=192.168.103.113"
    echo "  $0 --stop"
    echo ""
}

# 停止所有FaaSFlow进程
stop_system() {
    print_info "正在停止FaaSFlow系统..."
    
    # 停止Python进程
    pkill -f "proxy.py" 2>/dev/null
    pkill -f "gateway.py" 2>/dev/null
    
    # 等待进程停止
    sleep 2
    
    print_info "正在清理Docker容器..."
    docker ps -q --filter "ancestor=workflow_base" | xargs -r docker stop
    docker ps -aq --filter "ancestor=workflow_base" | xargs -r docker rm
    
    print_success "系统已停止"
}

# 查看系统状态
check_status() {
    print_info "检查FaaSFlow系统状态..."
    echo ""
    
    # 检查进程状态
    echo "=== 进程状态 ==="
    if pgrep -f "gateway.py" > /dev/null; then
        print_success "Gateway进程正在运行 (PID: $(pgrep -f 'gateway.py'))"
    else
        print_warning "Gateway进程未运行"
    fi
    
    if pgrep -f "proxy.py" > /dev/null; then
        print_success "Proxy进程正在运行 (PID: $(pgrep -f 'proxy.py' | tr '\n' ' '))"
    else
        print_warning "Proxy进程未运行"
    fi
    
    echo ""
    echo "=== 网络端口状态 ==="
    
    # 检查端口状态
    if netstat -tlnp 2>/dev/null | grep -q ":7000"; then
        print_success "Gateway端口7000正在监听"
    else
        print_warning "Gateway端口7000未监听"
    fi
    
    if netstat -tlnp 2>/dev/null | grep -q ":8000"; then
        print_success "Proxy端口8000正在监听"
    else
        print_warning "Proxy端口8000未监听"
    fi
    
    echo ""
    echo "=== 数据库连接状态 ==="
    
    # 检查CouchDB连接
    if curl -s "http://${MASTER_IP}:5984/" > /dev/null 2>&1; then
        print_success "CouchDB连接正常"
    else
        print_error "CouchDB连接失败"
    fi
    
    # 检查Redis连接
    if command -v redis-cli > /dev/null && redis-cli ping > /dev/null 2>&1; then
        print_success "Redis连接正常"
    else
        print_warning "Redis连接失败或未安装"
    fi
}

# 配置系统模式
configure_mode() {
    local mode=$1
    print_info "配置系统为 ${mode} 模式..."
    
    # 备份配置文件
    cp config/config.py config/config.py.bak
    
    if [ "$mode" = "WorkerSP" ]; then
        sed -i "s/DATA_MODE = .*/DATA_MODE = 'optimized'/" config/config.py
        sed -i "s/CONTROL_MODE = .*/CONTROL_MODE = 'WorkerSP'/" config/config.py
        print_success "已配置为WorkerSP模式 (optimized data mode)"
    elif [ "$mode" = "MasterSP" ]; then
        sed -i "s/DATA_MODE = .*/DATA_MODE = 'raw'/" config/config.py
        sed -i "s/CONTROL_MODE = .*/CONTROL_MODE = 'MasterSP'/" config/config.py
        print_success "已配置为MasterSP模式 (raw data mode)"
    else
        print_error "未知模式: $mode"
        return 1
    fi
}

# 启动Gateway
start_gateway() {
    local ip=$1
    print_info "在 ${ip} 上启动Gateway..."
    
    cd src/workflow_manager
    nohup python3 gateway.py ${ip} 7000 > ../../logs/gateway.log 2>&1 &
    local pid=$!
    
    # 等待启动
    sleep 3
    
    if kill -0 $pid 2>/dev/null; then
        print_success "Gateway已启动 (PID: $pid)"
        echo "日志文件: logs/gateway.log"
    else
        print_error "Gateway启动失败"
        return 1
    fi
    
    cd - > /dev/null
}

# 启动Proxy
start_proxy() {
    local ip=$1
    print_info "在 ${ip} 上启动Proxy..."
    
    cd src/workflow_manager
    nohup python3 proxy.py ${ip} 8000 > ../../logs/proxy_${ip}.log 2>&1 &
    local pid=$!
    
    # 等待启动
    sleep 3
    
    if kill -0 $pid 2>/dev/null; then
        print_success "Proxy已启动 (PID: $pid)"
        echo "日志文件: logs/proxy_${ip}.log"
    else
        print_error "Proxy启动失败"
        return 1
    fi
    
    cd - > /dev/null
}

# 启动Master Proxy (仅MasterSP模式需要)
start_master_proxy() {
    local ip=$1
    print_info "在 ${ip} 上启动Master Proxy (MasterSP模式)..."
    
    cd src/workflow_manager
    
    # 启动Proxy服务
    print_info "启动Proxy服务..."
    nohup python3 proxy.py ${ip} 8000 > ../../logs/master_proxy.log 2>&1 &
    local proxy_pid=$!
    
    # 启动Gateway服务
    print_info "启动Gateway服务..."
    nohup python3 gateway.py ${ip} 7000 > ../../logs/gateway.log 2>&1 &
    local gateway_pid=$!
    
    # 等待启动
    sleep 3
    
    # 检查Proxy是否启动成功
    if kill -0 $proxy_pid 2>/dev/null; then
        print_success "Master Proxy已启动 (PID: $proxy_pid)"
        print_info "Proxy服务可通过 http://${ip}:8000 访问"
        echo "Proxy日志文件: logs/master_proxy.log"
    else
        print_error "Master Proxy启动失败"
    fi
    
    # 检查Gateway是否启动成功
    if kill -0 $gateway_pid 2>/dev/null; then
        print_success "Master Gateway已启动 (PID: $gateway_pid)"
        print_info "Gateway服务可通过 http://${ip}:7000 访问"
        echo "Gateway日志文件: logs/gateway.log"
    else
        print_error "Master Gateway启动失败"
    fi
    
    # 如果任一服务启动失败，返回错误
    if ! kill -0 $proxy_pid 2>/dev/null || ! kill -0 $gateway_pid 2>/dev/null; then
        return 1
    fi
    
    print_success "Master服务组 (Proxy + Gateway) 已完全启动"
    cd - > /dev/null
}

# 创建日志目录
mkdir -p logs

# 解析命令行参数
MODE=""
COMPONENT=""
IP=""
STOP=false
STATUS=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --mode=*)
            MODE="${1#*=}"
            shift
            ;;
        --component=*)
            COMPONENT="${1#*=}"
            shift
            ;;
        --ip=*)
            IP="${1#*=}"
            shift
            ;;
        --stop)
            STOP=true
            shift
            ;;
        --status)
            STATUS=true
            shift
            ;;
        --help)
            show_usage
            exit 0
            ;;
        *)
            print_error "未知参数: $1"
            show_usage
            exit 1
            ;;
    esac
done

# 执行相应操作
if $STOP; then
    stop_system
    exit 0
fi

if $STATUS; then
    check_status
    exit 0
fi

# 验证必要参数
if [ -z "$MODE" ] || [ -z "$COMPONENT" ] || [ -z "$IP" ]; then
    print_error "缺少必要参数"
    show_usage
    exit 1
fi

# 验证模式
if [ "$MODE" != "WorkerSP" ] && [ "$MODE" != "MasterSP" ]; then
    print_error "无效模式: $MODE (应为 WorkerSP 或 MasterSP)"
    exit 1
fi

# 验证组件
if [ "$COMPONENT" != "gateway" ] && [ "$COMPONENT" != "proxy" ] && [ "$COMPONENT" != "master-proxy" ]; then
    print_error "无效组件: $COMPONENT (应为 gateway, proxy, 或 master-proxy)"
    exit 1
fi

# 配置模式
configure_mode $MODE

# 启动相应组件
case $COMPONENT in
    gateway)
        start_gateway $IP
        ;;
    proxy)
        start_proxy $IP
        ;;
    master-proxy)
        if [ "$MODE" != "MasterSP" ]; then
            print_error "master-proxy组件仅在MasterSP模式下可用"
            exit 1
        fi
        start_master_proxy $IP
        ;;
esac

print_info "启动完成! 使用 '$0 --status' 检查系统状态"
