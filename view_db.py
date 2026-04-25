import sqlite3

def view_database():
    try:
        conn = sqlite3.connect('vehicles.db')
        cursor = conn.cursor()
        
        # Get list of tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = cursor.fetchall()
        
        if not tables:
            print("No tables found in the database.")
            return

        for table_name in tables:
            table_name = table_name[0]
            print(f"\n{'='*50}")
            print(f" TABLE: {table_name}")
            print(f"{'='*50}")
            
            # Get column names
            cursor.execute(f"PRAGMA table_info({table_name})")
            columns = [col[1] for col in cursor.fetchall()]
            
            # Get all rows
            cursor.execute(f"SELECT * FROM {table_name}")
            rows = cursor.fetchall()
            
            if not rows:
                print("Table is empty.")
                continue
                
            # Determine column widths for neat formatting
            col_widths = [len(col) for col in columns]
            for row in rows:
                for i, item in enumerate(row):
                    col_widths[i] = max(col_widths[i], len(str(item)))
                    
            # Create format string (e.g., "{:<5} | {:<15} | {:<10}")
            format_str = " | ".join([f"{{:<{width}}}" for width in col_widths])
            
            # Print header
            print(format_str.format(*columns))
            print("-" * (sum(col_widths) + 3 * (len(columns) - 1)))
            
            # Print rows
            for row in rows:
                print(format_str.format(*[str(item) for item in row]))
                
        conn.close()
    except Exception as e:
        print(f"Error accessing database: {e}")

if __name__ == "__main__":
    view_database()
