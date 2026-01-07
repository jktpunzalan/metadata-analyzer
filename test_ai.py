"""
Test script to verify AI integration
Run from inside the mdr container: docker exec mdr_app python test_ai.py
"""

import sys
import os

# Add current directory to path
sys.path.insert(0, '/app')

from ai_helper import is_ai_available, generate_column_description, detect_phi_column, generate_table_description

def test_ai_connection():
    """Test basic AI service availability"""
    print("=" * 60)
    print("Testing AI Connection")
    print("=" * 60)
    
    available = is_ai_available()
    print(f"AI Available: {available}")
    
    if not available:
        print("❌ AI service is not available!")
        print(f"AI_ENABLED: {os.environ.get('AI_ENABLED')}")
        print(f"AI_BASE_URL: {os.environ.get('AI_BASE_URL')}")
        return False
    
    print("✓ AI service is reachable\n")
    return True

def test_column_description():
    """Test column description generation"""
    print("=" * 60)
    print("Testing Column Description Generation")
    print("=" * 60)
    
    column_name = "patient_id"
    data_type = "VARCHAR"
    sample_values = ["PAT001", "PAT002", "PAT003", "PAT004", "PAT005"]
    
    print(f"Column: {column_name}")
    print(f"Type: {data_type}")
    print(f"Sample Values: {sample_values}")
    print("\nGenerating description...")
    
    description = generate_column_description(column_name, data_type, sample_values)
    
    if description:
        print(f"\n✓ Generated Description:\n{description}\n")
        return True
    else:
        print("❌ Failed to generate description\n")
        return False

def test_phi_detection():
    """Test PHI/PII detection"""
    print("=" * 60)
    print("Testing PHI Detection")
    print("=" * 60)
    
    # Test case 1: Should detect PHI
    test_cases = [
        {
            "column_name": "social_security_number",
            "data_type": "VARCHAR",
            "sample_values": ["123-45-6789", "987-65-4321"],
            "expected": True
        },
        {
            "column_name": "product_code",
            "data_type": "VARCHAR", 
            "sample_values": ["PROD001", "PROD002", "PROD003"],
            "expected": False
        }
    ]
    
    all_passed = True
    
    for i, test in enumerate(test_cases, 1):
        print(f"\nTest Case {i}: {test['column_name']}")
        print(f"Expected PHI: {test['expected']}")
        
        is_phi = detect_phi_column(
            test['column_name'],
            test['data_type'],
            test['sample_values']
        )
        
        print(f"Detected PHI: {is_phi}")
        
        if is_phi == test['expected']:
            print("✓ PASS")
        else:
            print("❌ FAIL")
            all_passed = False
    
    print()
    return all_passed

def test_table_description():
    """Test table description generation"""
    print("=" * 60)
    print("Testing Table Description Generation")
    print("=" * 60)
    
    table_name = "patients"
    column_names = ["patient_id", "first_name", "last_name", "date_of_birth", "email", "phone"]
    
    print(f"Table: {table_name}")
    print(f"Columns: {column_names}")
    print("\nGenerating description...")
    
    description = generate_table_description(table_name, column_names)
    
    if description:
        print(f"\n✓ Generated Description:\n{description}\n")
        return True
    else:
        print("❌ Failed to generate description\n")
        return False

def main():
    print("\n")
    print("╔" + "=" * 58 + "╗")
    print("║" + " " * 15 + "AI INTEGRATION TEST SUITE" + " " * 17 + "║")
    print("╚" + "=" * 58 + "╝")
    print()
    
    results = []
    
    # Test 1: Connection
    results.append(("AI Connection", test_ai_connection()))
    
    if results[0][1]:  # Only continue if connection works
        # Test 2: Column Description
        results.append(("Column Description", test_column_description()))
        
        # Test 3: PHI Detection
        results.append(("PHI Detection", test_phi_detection()))
        
        # Test 4: Table Description
        results.append(("Table Description", test_table_description()))
    
    # Summary
    print("=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)
    
    for test_name, passed in results:
        status = "✓ PASS" if passed else "❌ FAIL"
        print(f"{test_name:.<40} {status}")
    
    print("=" * 60)
    
    total = len(results)
    passed = sum(1 for _, p in results if p)
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed!")
        return 0
    else:
        print(f"\n⚠ {total - passed} test(s) failed")
        return 1

if __name__ == "__main__":
    exit(main())
