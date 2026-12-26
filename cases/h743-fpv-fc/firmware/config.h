#pragma once

/*
 * H743_FPV_FC_V1 — local custom board configuration candidate.
 * This is NOT an official Betaflight target or support claim.
 * NOT READY TO BUILD: TIM4_CH4 DMA request absence and pending DMA/build verification
 * are documented in BF452_Source_Verification_Report.md. Do not use to flash a flight controller.
 */
#define FC_TARGET_MCU STM32H743
#define SYSTEM_HSE_MHZ 16

/* Local identity placeholder only. Never substitute an official board ID here. */
/* TODO: project must choose and register an appropriate local board identity. */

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
#define DEFAULT_DSHOT_BITBANG DSHOT_BITBANG_AUTO
#define MOTOR1_PIN PD12
#define MOTOR2_PIN PD13
#define MOTOR3_PIN PD14
#define MOTOR4_PIN PD15
#define USE_LED_STRIP
#define LED_STRIP_PIN PA8

#define USE_ADC
#define ADC_INSTANCE ADC1
#define ADC_VBAT_PIN PC0
#define ADC_CURR_PIN PC1
#define DEFAULT_VOLTAGE_METER_SOURCE VOLTAGE_METER_ADC
#define DEFAULT_VOLTAGE_METER_SCALE 174
#define DEFAULT_CURRENT_METER_SOURCE CURRENT_METER_ADC

#define USE_BEEPER
#define BEEPER_PIN PE12
/* BEEPER_INVERTED is intentional: hardware expects a high-true GPIO signal. */
#define BEEPER_INVERTED

#define LED0_PIN PE13
#define LED1_PIN PE14

#define USE_PINIO
#define USE_PINIOBOX
#define PINIO1_PIN PE15
#define PINIO1_CONFIG (PINIO_CONFIG_MODE_OUT_PP | PINIO_CONFIG_OUT_INVERTED)
#define PINIO1_BOX 40

/*
 * Deliberately not finalized here:
 * - TIMER_PIN_MAPPING / TIMER_PIN_MAP DMA option values: verify in a build tree.
 * - TIM4_CH4 DMA request is missing from the pinned H743 HAL request table.
 * - SPI3 MOSI PB5 AF7, SPI3 SCK PB3 AF6 and MISO PB4 AF6 are supported
 *   by the STM32H7-specific pin table; see the report for source line evidence.
 * - Current meter scale is hardware-dependent and not set here.
 */
