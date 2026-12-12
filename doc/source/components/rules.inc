.. list-table::
   :header-rows: 1
   :widths: 20 44 22 14

   * - Rule
     - What the standard requires
     - IEEE Std 802.3-2022
     - Broken on purpose in
   * - ``PREAMBLE``
     - The preamble is 7 octets of 10101010 (on an XGMII the first is the Start)
     - 22.2.3.2.1, 35.2.3.2.1, 46.2.2
     - gmii-errors
   * - ``SFD``
     - A packet carries a start frame delimiter
     - 3.2.2, 22.2.2.8, 35.2.2.8
     - gmii-errors
   * - ``MIN_FRAME``
     - A frame is at least minFrameSize (64 octets)
     - 4.2.3.3, Table 4-2
     - gmii-errors
   * - ``MAX_FRAME``
     - A frame is no longer than the largest frame size supported
     - 3.2.7, Table 4-2
     - gmii-errors
   * - ``FCS``
     - The frame check sequence matches the frame
     - 3.2.9, 3.4 c
     - gmii-errors, gmii-dut-mac, xgmii-dut-mac
   * - ``LENGTH``
     - A length in Length/Type agrees with the MAC client data
     - 3.2.6, 3.4 a
     - gmii-errors
   * - ``ALIGNMENT``
     - A frame is a whole number of octets
     - 3.4 b, 22.2.3.5
     - 
   * - ``ERROR``
     - No error is signalled inside a frame
     - 22.2.2.5, 22.2.2.10, 35.2.2.5, 35.2.2.9, 46.3.3
     - gmii-errors, xgmii-errors, mii-dut-phy, gmii-dut-mac, xgmii-dut-mac
   * - ``IPG``
     - The inter-packet gap is at least the minimum
     - Table 4-2, 46.2.1, 81.2.1
     - gmii-errors, xgmii-errors
   * - ``DIC``
     - The Deficit Idle Count stays within its bound
     - 46.3.1.4, 81.3.1.4
     - xgmii-errors
   * - ``START_LANE``
     - The Start control character is in lane 0
     - 46.2.2, 46.3.1.4, 81.2.2
     - xgmii-errors
   * - ``CONTROL_IN_FRAME``
     - A frame ends with Terminate, not another control character
     - 46.3.3.1
     - xgmii-errors
   * - ``DATA_OUTSIDE_FRAME``
     - No data octets between frames
     - 46.2, 46.3.1.2
     - 
   * - ``TERMINATE``
     - Terminate ends a frame only
     - 46.2.4
     - 
   * - ``RESERVED_CODE``
     - No reserved encoding
     - Tables 22-1, 22-2, 35-1, 35-2, 46-3, 46-4
     - 
   * - ``SEQUENCE_LANE``
     - A Sequence control character is in lane 0
     - Table 46-3, 81.3.4
     - 
   * - ``SEQUENCE_RESERVED``
     - A Sequence ordered set is one of those defined
     - Table 46-5, Table 81-5
     - xgmii-errors
   * - ``LPI_LANES``
     - LPI is signalled on all lanes together
     - Table 46-3
     - 
   * - ``LPI``
     - Low power idle only on a link with Energy-Efficient Ethernet, and never on the 800GMII
     - 22.2.2.4, 35.2.2.4, 46.3.1.5, 78, 170.3
     - gmii-errors, xgmii-errors
   * - ``CARRIER_EXTEND``
     - Carrier extension directly follows a frame
     - 35.2.2.4, 35.2.2.8
     - gmii-errors
   * - ``MAC_CONTROL_SIZE``
     - A MAC Control frame is minFrameSize long
     - 31.4.1
     - gmii-errors
   * - ``PAUSE_DA``
     - A PAUSE or PFC frame goes to 01-80-C2-00-00-01 or to an individual address
     - 31B.1, 31B.3.3, 31D.1
     - gmii-errors
   * - ``PAUSE_RESPONSE``
     - No data frame starts while a PAUSE holds its sender
     - 31B.3.7
     - gmii-pause
   * - ``RS_FAULT_TX``
     - A Reconciliation Sublayer sends Remote Fault only
     - 46.3.4
     - xgmii-errors
   * - ``LINK_FAULT_RESPONSE``
     - The transmit path answers a link fault: Remote Fault for Local Fault, Idle otherwise, and no frames
     - 46.3.4.3
     - xgmii-errors
   * - ``CLOCK``
     - The clock runs at the frequency of the speed
     - 22.2.2.1, 35.2.2.1, 46.3.1.1, 81.3.1.1, 106.3
     - 
   * - ``UNKNOWN``
     - No X or Z on the interface
     - 22.2.2, 35.2.2, 46.3
     - 
