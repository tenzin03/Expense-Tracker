
import re
import logging
from PIL import Image
from typing import Dict, Optional
from datetime import datetime, date

try:
    import pytesseract
    from PIL import Image
    import numpy as np
    import cv2
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False
    logging.warning("OCR dependencies not installed. Install pytesseract, pillow, opencv-python, numpy")

logger = logging.getLogger(__name__)


def preprocess_image(image_path: str) -> Image.Image:
    """Preprocess image for better OCR accuracy."""
    try:
        img = cv2.imread(image_path)
        if img is None:
            # Try opening with PIL if cv2 fails
            return Image.open(image_path)
        
        # Convert to grayscale
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        
        # Apply thresholding
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        
        # Denoise
        denoised = cv2.fastNlMeansDenoising(thresh, None, 10, 7, 21)
        
        return Image.fromarray(denoised)
    except Exception as e:
        logger.warning(f"Image preprocessing failed: {e}, using original")
        return Image.open(image_path)


def extract_text_from_image(image_path: str) -> str:
    """Extract all text from receipt image using OCR."""
    if not OCR_AVAILABLE:
        return ""
    
    try:
        processed_img = preprocess_image(image_path)
        text = pytesseract.image_to_string(processed_img, lang='eng')
        return text
    except Exception as e:
        logger.error(f"OCR extraction failed: {e}")
        return ""


def extract_amount(text: str) -> Optional[float]:
    """Extract amount from OCR text using regex patterns."""
    # Common patterns: ₹123.45, Rs 1234, 1234.50, Total: 1234, etc.
    patterns = [
        r'(?:total|amount|sum|pay|paid|balance)[\s:]*[₹rs]*[\s]*(\d+[.,]\d{2})',
        r'[₹rs][\s]*(\d+[.,]\d{2})',
        r'(\d+[.,]\d{2})',
        r'(\d{3,})',  # Fallback for amounts without decimals
    ]
    
    for pattern in patterns:
        matches = re.findall(pattern, text.lower(), re.IGNORECASE)
        if matches:
            # Take the largest number (usually the total)
            amounts = []
            for match in matches:
                try:
                    # Replace comma with dot for decimal
                    amount_str = match.replace(',', '.')
                    amount = float(amount_str)
                    amounts.append(amount)
                except ValueError:
                    continue
            
            if amounts:
                return max(amounts)
    
    return None


def extract_date(text: str) -> Optional[str]:
    """Extract date from OCR text."""
    # Common date patterns
    patterns = [
        r'(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})',  # DD/MM/YYYY or DD-MM-YYYY
        r'(\d{4}[/-]\d{1,2}[/-]\d{1,2})',    # YYYY/MM/DD
        r'(\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{2,4})',  # DD Month YYYY
    ]
    
    for pattern in patterns:
        match = re.search(pattern, text.lower())
        if match:
            date_str = match.group(1)
            try:
                # Try parsing different formats
                for fmt in ['%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%Y-%m-%d', '%d %B %Y', '%d %b %Y']:
                    try:
                        parsed = datetime.strptime(date_str, fmt)
                        return parsed.strftime('%Y-%m-%d')
                    except ValueError:
                        continue
            except Exception:
                continue
    
    # If no date found, return today's date
    return date.today().strftime('%Y-%m-%d')


def extract_merchant(text: str) -> Optional[str]:
    """Extract merchant/store name from OCR text."""
    # Look for common merchant indicators
    lines = text.split('\n')
    
    # Usually merchant name is in first few lines
    for i, line in enumerate(lines[:5]):
        line = line.strip()
        if len(line) > 3 and len(line) < 50:
            # Skip lines that look like addresses or numbers
            if not re.match(r'^\d+', line) and not '@' in line:
                # Check if it looks like a business name
                if any(word in line.lower() for word in ['store', 'shop', 'restaurant', 'cafe', 'mart', 'market']):
                    return line
                # Or if it's the first substantial line
                if i == 0 and len(line.split()) <= 5:
                    return line
    
    return None


def extract_receipt_data(image_path: str) -> Dict[str, any]:
    """
    Extract expense data from receipt image.
    Returns dict with amount, date, description (merchant), and raw_text.
    """
    if not OCR_AVAILABLE:
        return {
            'error': 'OCR dependencies not installed. Please install pytesseract, pillow, opencv-python, numpy'
        }
    
    raw_text = extract_text_from_image(image_path)
    
    if not raw_text.strip():
        return {
            'error': 'Could not extract text from image. Please ensure image is clear and readable.'
        }
    
    amount = extract_amount(raw_text)
    date_str = extract_date(raw_text)
    merchant = extract_merchant(raw_text)
    
    return {
        'amount': amount,
        'date': date_str,
        'description': merchant or 'Receipt expense',
        'raw_text': raw_text[:500],  # Limit raw text length
        'merchant': merchant,
    }

