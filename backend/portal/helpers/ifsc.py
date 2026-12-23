"""The bank an IFSC belongs to.

An IFSC is 11 characters: a 4-letter bank code assigned by the RBI, a 0, then a 6-character branch code
(e.g. SBIN0001105 → State Bank of India). Only the bank is read from it here; the branch is not looked up.
Unknown codes return None, so callers can say the bank was not recognised instead of guessing.
"""

import re

IFSC = re.compile(r'^[A-Z]{4}0[A-Z0-9]{6}$')

BANKS = {
    # Public sector banks
    'SBIN': 'State Bank of India', 'PUNB': 'Punjab National Bank', 'BARB': 'Bank of Baroda', 'CNRB': 'Canara Bank',
    'UBIN': 'Union Bank of India', 'BKID': 'Bank of India', 'IDIB': 'Indian Bank', 'CBIN': 'Central Bank of India',
    'IOBA': 'Indian Overseas Bank', 'MAHB': 'Bank of Maharashtra', 'UCBA': 'UCO Bank', 'PSIB': 'Punjab & Sind Bank',
    # Private sector banks
    'HDFC': 'HDFC Bank', 'ICIC': 'ICICI Bank', 'UTIB': 'Axis Bank', 'KKBK': 'Kotak Mahindra Bank', 'IBKL': 'IDBI Bank',
    'YESB': 'YES Bank', 'INDB': 'IndusInd Bank', 'IDFB': 'IDFC FIRST Bank', 'FDRL': 'Federal Bank', 'RATN': 'RBL Bank',
    'BDBL': 'Bandhan Bank', 'SIBL': 'South Indian Bank', 'KVBL': 'Karur Vysya Bank', 'CIUB': 'City Union Bank',
    'KARB': 'Karnataka Bank', 'DCBL': 'DCB Bank', 'CSBK': 'CSB Bank', 'TMBL': 'Tamilnad Mercantile Bank',
    'JAKA': 'Jammu & Kashmir Bank', 'DLXB': 'Dhanlaxmi Bank', 'NTBL': 'Nainital Bank',
    # Small finance and payments banks
    'AUBL': 'AU Small Finance Bank', 'ESFB': 'Equitas Small Finance Bank', 'UJVN': 'Ujjivan Small Finance Bank',
    'ESMF': 'ESAF Small Finance Bank', 'SURY': 'Suryoday Small Finance Bank', 'UTKS': 'Utkarsh Small Finance Bank',
    'JSFB': 'Jana Small Finance Bank', 'AIRP': 'Airtel Payments Bank', 'PYTM': 'Paytm Payments Bank',
    'IPOS': 'India Post Payments Bank', 'FINO': 'Fino Payments Bank', 'JIOP': 'Jio Payments Bank',
    # Foreign banks
    'HSBC': 'HSBC', 'SCBL': 'Standard Chartered Bank', 'CITI': 'Citibank', 'DBSS': 'DBS Bank India',
    'DEUT': 'Deutsche Bank', 'STCB': 'SBM Bank India',
}


def bank_from_ifsc(ifsc):
    code = (ifsc or '').strip().upper()
    return BANKS.get(code[:4]) if IFSC.match(code) else None
