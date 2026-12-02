# cs_csv.py - one telemetry frame as a CSV line. Shared by the ground station
# (console + tools/ground_logger.py) and the flight board's SD log, so both
# logs have identical columns.


CSV_HEADER = ("TLM,seq,boot_id,uptime_ms,state,link,valid,flags,fault,st_b1,st_b2,st_imu,st_pow,st_sd,"
              "p1_pa,t1_c,p2_pa,t2_c,alt_m,ax_g,ay_g,az_g,gx_dps,gy_dps,gz_dps,imu_t_c,bus_v,current_ma,"
              "acked_seq,tx_fail,ack_miss,ack_rssi,gs_uptime_ms,gs_rssi")


def csv_line(t):
    def c(v):
        return "" if v is None else str(v)
    a = t.accel_g or (None, None, None)
    g = t.gyro_dps or (None, None, None)
    vals = [t.seq, t.boot_id, t.uptime_ms, t.state, t.link, t.valid, t.flags, t.fault] + list(t.status) + [
        t.p1_pa, t.t1_c, t.p2_pa, t.t2_c, t.alt_m, a[0], a[1], a[2], g[0], g[1], g[2], t.imu_temp_c, t.bus_v,
        t.current_ma, t.acked_seq, t.tx_fail, t.ack_miss, t.ack_rssi,
        getattr(t, "gs_uptime_ms", None), getattr(t, "gs_rssi", None)]
    return "TLM," + ",".join(c(v) for v in vals)
