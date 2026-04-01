"""
=============================================================================
🗄️ DATABASE INITIALIZATION FROM CSV
=============================================================================

功能: 从 singapore-house-prices.csv 初始化 property_listings.db 数据库

使用方法:
    python3 init_db_from_csv.py

要求:
    - singapore-house-prices.csv 必须在同一目录下

作者: DSS5105 Capstone Project Team
=============================================================================
"""

import sqlite3
import csv
import json
import os


def init_property_db_from_csv():
    """
    从 CSV 文件初始化房源数据库
    """
    csv_file = "singapore-house-prices.csv"
    
    # 检查 CSV 文件是否存在
    if not os.path.exists(csv_file):
        print(f"❌ Error: {csv_file} not found!")
        print(f"Please place the CSV file in the same directory as this script.")
        return
    
    print("🔧 Initializing property database from CSV...")
    
    # 连接数据库（如果不存在会自动创建）
    conn = sqlite3.connect("property_listings.db")
    c = conn.cursor()
    
    # 删除旧表（如果存在）
    c.execute('DROP TABLE IF EXISTS properties')
    
    # 创建新表结构（适配 CSV 数据）
    c.execute('''
        CREATE TABLE properties (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            host_id INTEGER,
            host_name TEXT,
            neighbourhood_group TEXT,
            neighbourhood TEXT,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            room_type TEXT,
            price INTEGER NOT NULL,
            minimum_nights INTEGER,
            number_of_reviews INTEGER,
            last_review TEXT,
            reviews_per_month REAL,
            calculated_host_listings_count INTEGER,
            availability_365 INTEGER
        )
    ''')
    
    # 读取 CSV 并插入数据
    count = 0
    skipped = 0
    
    with open(csv_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        
        for row in reader:
            try:
                # 清理和转换数据
                property_id = int(row['id'])
                name = row['name'].strip() if row['name'] else f"Property {property_id}"
                host_id = int(row['host_id']) if row['host_id'] else None
                host_name = row['host_name'].strip() if row['host_name'] else "Unknown"
                neighbourhood_group = row['neighbourhood_group'].strip() if row['neighbourhood_group'] else "Unknown"
                neighbourhood = row['neighbourhood'].strip() if row['neighbourhood'] else "Unknown"
                latitude = float(row['latitude'])
                longitude = float(row['longitude'])
                room_type = row['room_type'].strip() if row['room_type'] else "Unknown"
                price = int(float(row['price'])) if row['price'] else 0
                minimum_nights = int(row['minimum_nights']) if row['minimum_nights'] else 1
                number_of_reviews = int(row['number_of_reviews']) if row['number_of_reviews'] else 0
                last_review = row['last_review'].strip() if row['last_review'] else None
                reviews_per_month = float(row['reviews_per_month']) if row['reviews_per_month'] else 0.0
                calculated_host_listings_count = int(row['calculated_host_listings_count']) if row['calculated_host_listings_count'] else 1
                availability_365 = int(row['availability_365']) if row['availability_365'] else 0
                
                # 过滤：只保留价格合理的房源（50-10000 SGD）
                if price < 50 or price > 10000:
                    skipped += 1
                    continue
                
                # 插入数据
                c.execute('''
                    INSERT INTO properties VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    property_id, name, host_id, host_name, neighbourhood_group,
                    neighbourhood, latitude, longitude, room_type, price,
                    minimum_nights, number_of_reviews, last_review,
                    reviews_per_month, calculated_host_listings_count,
                    availability_365
                ))
                
                count += 1
                
                # 显示进度
                if count % 1000 == 0:
                    print(f"   Processed {count} properties...")
            
            except Exception as e:
                skipped += 1
                # print(f"   ⚠️ Skipped row due to error: {e}")
                continue
    
    conn.commit()
    conn.close()
    
    print(f"\n✅ Database initialized successfully!")
    print(f"📊 Added {count} properties to the database")
    print(f"⏭️  Skipped {skipped} entries (invalid data or price out of range)")
    print(f"💾 Database file: property_listings.db")
    print(f"\n📍 Data includes:")
    print(f"   - Regions: Central, North, East, West, North-East")
    print(f"   - Room types: Private room, Entire home/apt, Shared room")
    print(f"   - Price range: $50 - $10,000/night")
    print(f"\nYou can now run: streamlit run app.py")


def show_sample_data():
    """
    显示数据库中的示例数据
    """
    if not os.path.exists("property_listings.db"):
        print("❌ Database not found. Run init_db_from_csv() first.")
        return
    
    conn = sqlite3.connect("property_listings.db")
    c = conn.cursor()
    
    print("\n" + "="*80)
    print("📊 SAMPLE DATA (First 5 properties)")
    print("="*80)
    
    c.execute("""
        SELECT id, name, neighbourhood_group, neighbourhood, room_type, price, latitude, longitude
        FROM properties
        LIMIT 5
    """)
    
    for row in c.fetchall():
        print(f"\nID: {row[0]}")
        print(f"Name: {row[1]}")
        print(f"Location: {row[3]}, {row[2]}")
        print(f"Type: {row[4]}")
        print(f"Price: ${row[5]}/night")
        print(f"Coordinates: ({row[6]}, {row[7]})")
    
    # 统计信息
    print("\n" + "="*80)
    print("📈 STATISTICS")
    print("="*80)
    
    c.execute("SELECT COUNT(*) FROM properties")
    total = c.fetchone()[0]
    print(f"Total properties: {total}")
    
    c.execute("SELECT AVG(price) FROM properties")
    avg_price = c.fetchone()[0]
    print(f"Average price: ${avg_price:.2f}/night")
    
    c.execute("SELECT neighbourhood_group, COUNT(*) FROM properties GROUP BY neighbourhood_group")
    print(f"\nBy Region:")
    for region, count in c.fetchall():
        print(f"  {region}: {count} properties")
    
    c.execute("SELECT room_type, COUNT(*) FROM properties GROUP BY room_type")
    print(f"\nBy Room Type:")
    for room_type, count in c.fetchall():
        print(f"  {room_type}: {count} properties")
    
    conn.close()


if __name__ == "__main__":
    # 初始化数据库
    init_property_db_from_csv()
    
    # 显示示例数据
    show_sample_data()
