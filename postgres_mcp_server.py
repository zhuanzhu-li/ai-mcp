#!/usr/bin/env python3
"""
PostgreSQL MCP 服务器
提供数据库查询功能的 MCP 服务器实现
"""
from dotenv import load_dotenv
import asyncio
import logging
import os
from typing import Any, Optional
from contextlib import asynccontextmanager

import psycopg2
from psycopg2.extras import RealDictCursor
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent, ImageContent, EmbeddedResource
# 加载环境变量
load_dotenv()
# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 数据库连接配置
DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", "5432")),
    "database": os.getenv("DB_NAME", "postgres"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", ""),
}


class PostgresMCPServer:
    """PostgreSQL MCP 服务器类"""
    
    def __init__(self):
        self.server = Server("postgres-mcp-server")
        self.connection: Optional[Any] = None
        
        # 注册工具处理器
        self.setup_handlers()
    
    def get_connection(self):
        """获取数据库连接"""
        if self.connection is None or self.connection.closed:
            logger.info("创建新的数据库连接")
            self.connection = psycopg2.connect(**DB_CONFIG)
        return self.connection
    
    def close_connection(self):
        """关闭数据库连接"""
        if self.connection and not self.connection.closed:
            logger.info("关闭数据库连接")
            self.connection.close()
    
    def setup_handlers(self):
        """设置 MCP 处理器"""
        
        @self.server.list_tools()
        async def list_tools() -> list[Tool]:
            """列出所有可用的工具"""
            return [
                Tool(
                    name="query",
                    description="执行 SQL 查询语句（SELECT）",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "sql": {
                                "type": "string",
                                "description": "要执行的 SQL 查询语句"
                            },
                            "params": {
                                "type": "array",
                                "description": "SQL 参数（可选，用于参数化查询）",
                                "items": {"type": ["string", "number", "boolean", "null"]},
                                "default": []
                            }
                        },
                        "required": ["sql"]
                    }
                ),
                Tool(
                    name="execute",
                    description="执行 SQL 修改语句（INSERT, UPDATE, DELETE）",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "sql": {
                                "type": "string",
                                "description": "要执行的 SQL 修改语句"
                            },
                            "params": {
                                "type": "array",
                                "description": "SQL 参数（可选，用于参数化查询）",
                                "items": {"type": ["string", "number", "boolean", "null"]},
                                "default": []
                            }
                        },
                        "required": ["sql"]
                    }
                ),
                Tool(
                    name="list_tables",
                    description="列出数据库中所有的表",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "schema": {
                                "type": "string",
                                "description": "模式名称（默认为 public）",
                                "default": "public"
                            }
                        }
                    }
                ),
                Tool(
                    name="describe_table",
                    description="获取表结构信息（列名、数据类型等）",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "table_name": {
                                "type": "string",
                                "description": "表名"
                            },
                            "schema": {
                                "type": "string",
                                "description": "模式名称（默认为 public）",
                                "default": "public"
                            }
                        },
                        "required": ["table_name"]
                    }
                ),
                Tool(
                    name="get_table_info",
                    description="获取表的详细信息，包括行数、大小等",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "table_name": {
                                "type": "string",
                                "description": "表名"
                            },
                            "schema": {
                                "type": "string",
                                "description": "模式名称（默认为 public）",
                                "default": "public"
                            }
                        },
                        "required": ["table_name"]
                    }
                ),
            ]
        
        @self.server.call_tool()
        async def call_tool(name: str, arguments: Any) -> list[TextContent]:
            """处理工具调用"""
            try:
                if name == "query":
                    result = await self.handle_query(arguments)
                elif name == "execute":
                    result = await self.handle_execute(arguments)
                elif name == "list_tables":
                    result = await self.handle_list_tables(arguments)
                elif name == "describe_table":
                    result = await self.handle_describe_table(arguments)
                elif name == "get_table_info":
                    result = await self.handle_get_table_info(arguments)
                else:
                    result = f"未知的工具: {name}"
                
                return [TextContent(type="text", text=str(result))]
            
            except Exception as e:
                error_msg = f"执行工具 '{name}' 时出错: {str(e)}"
                logger.error(error_msg, exc_info=True)
                return [TextContent(type="text", text=error_msg)]
    
    async def handle_query(self, arguments: dict) -> str:
        """处理查询请求"""
        sql = arguments.get("sql", "")
        params = arguments.get("params", [])
        
        logger.info(f"执行查询: {sql}")
        
        conn = self.get_connection()
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        
        try:
            if params:
                cursor.execute(sql, params)
            else:
                cursor.execute(sql)
            
            rows = cursor.fetchall()
            
            if not rows:
                return "查询成功，但没有返回结果"
            
            # 格式化输出
            result = f"查询返回 {len(rows)} 行数据:\n\n"
            
            # 获取列名
            columns = list(rows[0].keys())
            
            # 创建表格
            result += " | ".join(columns) + "\n"
            result += "-" * (len(" | ".join(columns))) + "\n"
            
            for row in rows:
                result += " | ".join(str(row[col]) for col in columns) + "\n"
            
            return result
        
        finally:
            cursor.close()
    
    async def handle_execute(self, arguments: dict) -> str:
        """处理执行（修改）请求"""
        sql = arguments.get("sql", "")
        params = arguments.get("params", [])
        
        logger.info(f"执行修改: {sql}")
        
        conn = self.get_connection()
        cursor = conn.cursor()
        
        try:
            if params:
                cursor.execute(sql, params)
            else:
                cursor.execute(sql)
            
            affected_rows = cursor.rowcount
            conn.commit()
            
            return f"执行成功，影响了 {affected_rows} 行"
        
        except Exception as e:
            conn.rollback()
            raise e
        
        finally:
            cursor.close()
    
    async def handle_list_tables(self, arguments: dict) -> str:
        """列出所有表"""
        schema = arguments.get("schema", "public")
        
        logger.info(f"列出模式 '{schema}' 中的表")
        
        sql = """
            SELECT table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = %s
            ORDER BY table_name
        """
        
        conn = self.get_connection()
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        
        try:
            cursor.execute(sql, (schema,))
            tables = cursor.fetchall()
            
            if not tables:
                return f"模式 '{schema}' 中没有找到表"
            
            result = f"模式 '{schema}' 中的表（共 {len(tables)} 个）:\n\n"
            
            for table in tables:
                result += f"- {table['table_name']} ({table['table_type']})\n"
            
            return result
        
        finally:
            cursor.close()
    
    async def handle_describe_table(self, arguments: dict) -> str:
        """描述表结构"""
        table_name = arguments.get("table_name")
        schema = arguments.get("schema", "public")
        
        logger.info(f"描述表: {schema}.{table_name}")
        
        sql = """
            SELECT 
                column_name,
                data_type,
                character_maximum_length,
                is_nullable,
                column_default
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
            ORDER BY ordinal_position
        """
        
        conn = self.get_connection()
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        
        try:
            cursor.execute(sql, (schema, table_name))
            columns = cursor.fetchall()
            
            if not columns:
                return f"表 '{schema}.{table_name}' 不存在或没有列"
            
            result = f"表 '{schema}.{table_name}' 的结构:\n\n"
            result += "列名 | 数据类型 | 可空 | 默认值\n"
            result += "-" * 60 + "\n"
            
            for col in columns:
                col_type = col['data_type']
                if col['character_maximum_length']:
                    col_type += f"({col['character_maximum_length']})"
                
                nullable = "YES" if col['is_nullable'] == 'YES' else "NO"
                default = col['column_default'] or "无"
                
                result += f"{col['column_name']} | {col_type} | {nullable} | {default}\n"
            
            return result
        
        finally:
            cursor.close()
    
    async def handle_get_table_info(self, arguments: dict) -> str:
        """获取表的详细信息"""
        table_name = arguments.get("table_name")
        schema = arguments.get("schema", "public")
        
        logger.info(f"获取表信息: {schema}.{table_name}")
        
        conn = self.get_connection()
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        
        try:
            # 获取行数
            count_sql = f'SELECT COUNT(*) as count FROM "{schema}"."{table_name}"'
            cursor.execute(count_sql)
            count_result = cursor.fetchone()
            row_count = count_result['count']
            
            # 获取表大小
            size_sql = """
                SELECT 
                    pg_size_pretty(pg_total_relation_size(%s)) as total_size,
                    pg_size_pretty(pg_relation_size(%s)) as table_size,
                    pg_size_pretty(pg_indexes_size(%s)) as indexes_size
            """
            full_table_name = f'"{schema}"."{table_name}"'
            cursor.execute(size_sql, (full_table_name, full_table_name, full_table_name))
            size_result = cursor.fetchone()
            
            result = f"表 '{schema}.{table_name}' 的信息:\n\n"
            result += f"行数: {row_count}\n"
            result += f"表大小: {size_result['table_size']}\n"
            result += f"索引大小: {size_result['indexes_size']}\n"
            result += f"总大小: {size_result['total_size']}\n"
            
            return result
        
        finally:
            cursor.close()
    
    async def run(self):
        """运行服务器"""
        try:
            logger.info("启动 PostgreSQL MCP 服务器")
            logger.info(f"数据库配置: {DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']}")
            
            # 测试数据库连接
            conn = self.get_connection()
            logger.info("数据库连接成功")
            
            # 运行服务器
            async with stdio_server() as (read_stream, write_stream):
                await self.server.run(
                    read_stream,
                    write_stream,
                    self.server.create_initialization_options()
                )
        
        except Exception as e:
            logger.error(f"服务器运行错误: {e}", exc_info=True)
            raise
        
        finally:
            self.close_connection()


async def main():
    """主函数"""
    server = PostgresMCPServer()
    await server.run()


if __name__ == "__main__":
   
    asyncio.run(main())

