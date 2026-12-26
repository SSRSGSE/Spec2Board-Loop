#pragma once

/*
 * H743_FPV_FC_V1 local custom-board candidate for Betaflight 4.5.4.
 * NOT AN OFFICIAL TARGET. NOT COMPILED OR BENCH-TESTED. Do not flash for flight.
 * Candidate DMA stream options below are static planning values only; build and
 * runtime allocation must be verified against the exact local target integration.
 */
#define FC_TARGET_MCU STM32H743
#define SYSTEM_HSE_MHZ 16

#define USE_VCP
#define USE_USB_DETECT
#define USB_DETECT_PIN PC8

#define USE_UART1
#define UART1_TX_PIN PA9
#define UART1_RX_PIN PA10
#define USE_UART2
#define UART2_TX_PIN PD5
#define UART2_RX_PIN PD6
#define USE_UART3
#define UART3_TX_PIN PD8
#define UART3_RX_PIN PD9
#define USE_UART4
#define UART4_TX_PIN PA0
#define UART4_RX_PIN PA1
#define USE_UART6
#define UART6_TX_PIN PC6
#define UART6_RX_PIN PC7
#define USE_UART7
#define UART7_TX_PIN PE8
#define UART7_RX_PIN PE7

#define USE_SPI
#define USE_SPI_DEVICE_1
#define USE_SPI_DEVICE_2
#define USE_SPI_DEVICE_3
#define SPI1_SCK_PIN PA5
#define SPI1_SDI_PIN PA6
#define SPI1_SDO_PIN PA7
#define SPI2_SCK_PIN PB13
#define SPI2_SDI_PIN PB14
#define SPI2_SDO_PIN PB15
#define SPI3_SCK_PIN PB3
#define SPI3_SDI_PIN PB4
#define SPI3_SDO_PIN PB5
#define SPI_FULL_RECONFIGURABILITY
#define USE_SPI_DMA_ENABLE_LATE
#define USE_GYRO
#define USE_ACC
#define USE_GYRO_SPI_ICM42605
#define USE_ACC_SPI_ICM42605
#define GYRO_1_SPI_INSTANCE SPI1
#define GYRO_1_CS_PIN PA4
#define GYRO_1_EXTI_PIN PC4
#define USE_EXTI
#define USE_GYRO_EXTI

#define USE_I2C
#define USE_I2C_DEVICE_1
#define I2C1_SCL_PIN PB8
#define I2C1_SDA_PIN PB9
#define USE_BARO
#define USE_BARO_DPS310
#define BARO_I2C_INSTANCE I2CDEV_1

#define USE_FLASH
#define USE_FLASHFS
#define USE_FLASH_M25P16
#define FLASH_SPI_INSTANCE SPI2
#define FLASH_CS_PIN PB12
#define USE_OSD
#define USE_MAX7456
#define MAX7456_SPI_INSTANCE SPI3
#define MAX7456_SPI_CS_PIN PB6

#define USE_DSHOT
#define USE_DSHOT_TELEMETRY
#define USE_DSHOT_BITBANG
#define DEFAULT_DSHOT_BITBANG DSHOT_BITBANG_ON
#define DSHOT_BITBANGED_TIMER_DEFAULT DSHOT_BITBANGED_TIMER_TIM8
#define DEFAULT_DSHOT_BURST DSHOT_DMAR_OFF
#define DEFAULT_DSHOT_TELEMETRY DSHOT_TELEMETRY_OFF
#define DEFAULT_MOTOR_DSHOT_SPEED PWM_TYPE_DSHOT300
#define MOTOR1_PIN PE9
#define MOTOR2_PIN PE11
#define MOTOR3_PIN PE13
#define MOTOR4_PIN PE14
#define USE_LED_STRIP
#define LED_STRIP_PIN PB0
#define LED0_PIN PE2
#define LED1_PIN PE3

#define USE_ADC
#define ADC_INSTANCE ADC1
#define ADC_VBAT_PIN PC0
#define ADC_CURR_PIN PC1
#define DEFAULT_VOLTAGE_METER_SOURCE VOLTAGE_METER_ADC
#define DEFAULT_VOLTAGE_METER_SCALE 174
#define DEFAULT_CURRENT_METER_SOURCE CURRENT_METER_ADC

#define USE_BEEPER
#define BEEPER_PIN PE12
#define BEEPER_INVERTED
#define USE_PINIO
#define USE_PINIOBOX
#define PINIO1_PIN PE15
#define PINIO1_CONFIG (PINIO_CONFIG_MODE_OUT_PP | PINIO_CONFIG_OUT_INVERTED)
#define PINIO1_BOX 40

/* CH options are consumed only by the Timer-DMA engine; Bitbang uses TIM8_CH1 option 0. */
#define TIMER_PIN_MAPPING \
    TIMER_PIN_MAP(0, PE9,  1,  8) \
    TIMER_PIN_MAP(1, PE11, 1,  9) \
    TIMER_PIN_MAP(2, PE13, 1, 10) \
    TIMER_PIN_MAP(3, PE14, 1, 11) \
    TIMER_PIN_MAP(4, PB0,  2, 12)

#define SPI1_RX_DMA_OPT 1
#define SPI1_TX_DMA_OPT 2
#define SPI2_RX_DMA_OPT 3
#define SPI2_TX_DMA_OPT 4
#define SPI3_RX_DMA_OPT 5
#define SPI3_TX_DMA_OPT 6
#define ADC1_DMA_OPT    7

/* Integrate with a locally approved identity; do not reuse an upstream board's IDs.
 * Leave UART DMA unused. Configure current scale, rotation and serial functions on bench.
 * The saved PG configuration overrides these defaults; review it before mode changes.
 */
